//! File-index traversal is local metadata only. Never touch an unverified mount or follow
//! a symlink, including a bind mount that happens to report the same device number.
use rustix::fd::OwnedFd;
use rustix::fs::{CWD, Dir, Mode, OFlags, ResolveFlags, openat2};
use std::{
    ffi::OsStr,
    fs,
    os::unix::ffi::OsStrExt,
    path::{Component, Path, PathBuf},
    time::{Duration, Instant},
};

#[derive(Clone, Debug)]
struct Mount {
    id: u64,
    parent: u64,
    path: PathBuf,
    local: bool,
}
#[derive(Debug)]
pub(crate) struct MountGuard {
    mounts: Vec<Mount>,
}

fn decode(s: &str) -> Option<PathBuf> {
    let b = s.as_bytes();
    let mut out = Vec::with_capacity(b.len());
    let mut i = 0;
    while i < b.len() {
        if b[i] == b'\\' {
            let oct = b.get(i + 1..i + 4)?;
            if oct.iter().any(|c| !(b'0'..=b'7').contains(c)) {
                return None;
            }
            let v =
                (oct[0] - b'0') as u16 * 64 + (oct[1] - b'0') as u16 * 8 + (oct[2] - b'0') as u16;
            out.push(u8::try_from(v).ok()?);
            i += 4;
        } else {
            out.push(b[i]);
            i += 1;
        }
    }
    Some(PathBuf::from(OsStr::from_bytes(&out)))
}
impl MountGuard {
    pub(crate) fn current() -> Self {
        let Ok(text) = fs::read_to_string("/proc/self/mountinfo") else {
            return Self { mounts: vec![] };
        };
        Self::parse(&text)
    }
    fn parse(text: &str) -> Self {
        let mut mounts = Vec::new();
        for line in text.lines() {
            let Some((a, b)) = line.split_once(" - ") else {
                continue;
            };
            let p: Vec<_> = a.split_whitespace().collect();
            let Some(kind) = b.split_whitespace().next() else {
                continue;
            };
            let (Some(id), Some(parent), Some(path)) = (
                p.first().and_then(|s| s.parse().ok()),
                p.get(1).and_then(|s| s.parse().ok()),
                p.get(4).and_then(|s| decode(s)),
            ) else {
                continue;
            };
            // Unknown and virtual/remote filesystems are not traversed. Real ext, btrfs,
            // xfs, local tmpfs and overlay fixtures are supported; no FUSE or network.
            let local = matches!(
                kind,
                "ext2" | "ext3" | "ext4" | "btrfs" | "xfs" | "f2fs" | "tmpfs" | "overlay" | "zfs"
            );
            mounts.push(Mount {
                id,
                parent,
                path,
                local,
            });
        }
        Self { mounts }
    }
    fn mount(&self, p: &Path) -> Option<&Mount> {
        if !p.is_absolute()
            || p.components()
                .any(|x| matches!(x, Component::ParentDir | Component::CurDir))
        {
            return None;
        }
        let deepest = self
            .mounts
            .iter()
            .filter(|m| p.starts_with(&m.path))
            .max_by_key(|m| m.path.components().count())?;
        if self
            .mounts
            .iter()
            .any(|m| p.starts_with(&m.path) && !m.local)
        {
            return None;
        }
        // Bubblewrap, private tmpfs and bind-over-bind can legitimately stack
        // local mounts at one path. Require exactly one provable top and a
        // single parent chain containing every layer; never choose by listing
        // order and never accept mixed local/remote layers.
        let layers: Vec<_> = self
            .mounts
            .iter()
            .filter(|m| m.path == deepest.path)
            .collect();
        let tops: Vec<_> = layers
            .iter()
            .copied()
            .filter(|m| {
                !layers
                    .iter()
                    .any(|child| child.parent == m.id && child.id != m.id)
            })
            .collect();
        if tops.len() != 1 {
            return None;
        }
        let top = tops[0];
        let mut seen = std::collections::HashSet::new();
        let mut cur = Some(top);
        while let Some(layer) = cur {
            if !layer.local || !seen.insert(layer.id) {
                return None;
            }
            cur = layers
                .iter()
                .copied()
                .find(|parent| parent.id == layer.parent);
        }
        (seen.len() == layers.len()).then_some(top)
    }

    fn open(&self, p: &Path, flags: OFlags) -> Option<OwnedFd> {
        let m = self.mount(p)?;
        // Open the known local anchor with all symlink resolution prohibited, then
        // use kernel NO_XDEV from that anchor to catch mount-change/path races.
        let anchor = openat2(
            CWD,
            &m.path,
            OFlags::PATH | OFlags::DIRECTORY | OFlags::CLOEXEC,
            Mode::empty(),
            ResolveFlags::NO_SYMLINKS | ResolveFlags::NO_MAGICLINKS,
        )
        .ok()?;
        let id = rustix::fs::statx(&anchor, "", rustix::fs::AtFlags::EMPTY_PATH, rustix::fs::StatxFlags::MNT_ID).ok()?;
        if id.stx_mask & rustix::fs::StatxFlags::MNT_ID.bits() == 0 || id.stx_mnt_id != m.id {
            return None;
        }
        let rel = p.strip_prefix(&m.path).ok()?;
        let rel = if rel.as_os_str().is_empty() {
            Path::new(".")
        } else {
            rel
        };
        openat2(
            &anchor,
            rel,
            flags | OFlags::CLOEXEC,
            Mode::empty(),
            ResolveFlags::BENEATH
                | ResolveFlags::NO_XDEV
                | ResolveFlags::NO_SYMLINKS
                | ResolveFlags::NO_MAGICLINKS,
        )
        .ok()
    }
    pub(crate) fn metadata(&self, p: &Path) -> Option<fs::Metadata> {
        let fd = self.open(p, OFlags::PATH)?;
        fs::File::from(fd).metadata().ok()
    }
    /// Read a bounded ordinary local file through one checked descriptor.
    /// Verify the saved identity before and after reading (no path reopen).
    pub(crate) fn read_regular_verified(
        &self,
        path: &Path,
        limit: usize,
        identity: impl Fn(&fs::Metadata) -> bool,
    ) -> Option<String> {
        String::from_utf8(self.read_regular_bytes_verified(path, limit, identity)?).ok()
    }
    pub(crate) fn read_regular_bytes_verified(
        &self, path:&Path, limit:usize, identity:impl Fn(&fs::Metadata)->bool
    ) -> Option<Vec<u8>> {
        use std::io::Read;
        let fd = self.open(path, OFlags::RDONLY | OFlags::NONBLOCK)?;
        let mut file = fs::File::from(fd);
        let before = file.metadata().ok()?;
        if !before.is_file() || before.len() > limit as u64 || !identity(&before) {
            return None;
        }
        let mut bytes = Vec::new();
        (&mut file)
            .take(limit as u64 + 1)
            .read_to_end(&mut bytes)
            .ok()?;
        let after = file.metadata().ok()?;
        if bytes.len() > limit
            || bytes.len() as u64 != before.len()
            || !after.is_file()
            || !identity(&after)
        {
            return None;
        }
        Some(bytes)
    }

    /// A lexical mountinfo check only; never resolves or touches the target.
    pub(crate) fn known_local(&self, path: &Path) -> bool {
        self.mount(path).is_some()
    }
    pub(crate) fn same_mount(&self, root: &Path, path: &Path) -> bool {
        matches!((self.mount(root),self.mount(path)),(Some(a),Some(b)) if a.id==b.id)
    }
    /// Enumerate installed desktop files through the same pinned directory/file
    /// descriptors. Never open a FIFO or follow a symlink after a metadata check.
    pub(super) fn desktop_entries(
        &self,
        dirs: &[PathBuf],
        mut visit: impl FnMut(&Path, &str),
    ) -> bool {
        use std::io::Read;
        let deadline = Instant::now() + Duration::from_millis(700);
        let mut seen = 0;
        for dir in dirs {
            let Some(fd) = self.open(dir, OFlags::RDONLY | OFlags::DIRECTORY) else {
                continue;
            };
            let Ok(entries) = Dir::read_from(&fd) else {
                continue;
            };
            for entry in entries {
                if seen >= 4096 || Instant::now() >= deadline {
                    return false;
                }
                seen += 1;
                let Ok(entry) = entry else { continue };
                let name = OsStr::from_bytes(entry.file_name().to_bytes());
                let p = dir.join(name);
                if p.extension() != Some(OsStr::new("desktop")) || !self.same_mount(dir, &p) {
                    continue;
                }
                let Ok(filefd) = openat2(
                    &fd,
                    name,
                    OFlags::RDONLY | OFlags::NONBLOCK | OFlags::CLOEXEC,
                    Mode::empty(),
                    ResolveFlags::BENEATH
                        | ResolveFlags::NO_XDEV
                        | ResolveFlags::NO_SYMLINKS
                        | ResolveFlags::NO_MAGICLINKS,
                ) else {
                    continue;
                };
                let f = fs::File::from(filefd);
                let Ok(meta) = f.metadata() else { continue };
                if !meta.is_file() || meta.len() > 262144 {
                    continue;
                }
                let mut bytes = Vec::new();
                if f.take(262145).read_to_end(&mut bytes).is_ok()
                    && bytes.len() <= 262144
                    && let Ok(text) = std::str::from_utf8(&bytes)
                {
                    visit(&p, text);
                }
            }
        }
        true
    }

    /// Bounded by visited entries (including directories and rejections), not only files.
    /// Stops once the time/entry budget expires; returns only safely resolved metadata.
    pub(super) fn walk(
        &self,
        roots: &[PathBuf],
        max_depth: usize,
        max_entries: usize,
        mut allowed: impl FnMut(&Path) -> bool,
        mut file: impl FnMut(&Path, fs::Metadata),
    ) -> bool {
        let deadline = Instant::now() + Duration::from_millis(800);
        let mut visited = 0usize;
        let mut complete = true;
        let mut queue = Vec::new();
        for root in roots {
            if allowed(root) && self.mount(root).is_some() {
                queue.push((root.clone(), root.clone(), 0usize));
            } else {
                complete = false;
            }
        }
        while let Some((root, dir, depth)) = queue.pop() {
            if visited >= max_entries || Instant::now() >= deadline {
                return false;
            }
            visited += 1;
            if !self.same_mount(&root, &dir) {
                complete = false;
                continue;
            }
            let Some(fd) = self.open(&dir, OFlags::RDONLY | OFlags::DIRECTORY) else {
                complete = false;
                continue;
            };
            let Ok(entries) = Dir::read_from(&fd) else {
                complete = false;
                continue;
            };
            for entry in entries {
                if visited >= max_entries || Instant::now() >= deadline {
                    return false;
                }
                visited += 1;
                let Ok(entry) = entry else {
                    complete = false;
                    continue;
                };
                let name = entry.file_name().to_bytes();
                if name == b"." || name == b".." {
                    continue;
                }
                let child = dir.join(OsStr::from_bytes(name));
                // Hidden/private and heavyweight generated directories remain excluded.
                if name.starts_with(b".")
                    || name == b"target"
                    || name == b"node_modules"
                    || !allowed(&child)
                {
                    continue;
                }
                if !self.same_mount(&root, &child) {
                    complete = false;
                    continue;
                }
                let Some(meta) = self.metadata(&child) else {
                    complete = false;
                    continue;
                };
                if meta.is_dir() {
                    if depth < max_depth {
                        queue.push((root.clone(), child, depth + 1));
                    } else {
                        complete = false;
                    }
                } else if meta.is_file() {
                    file(&child, meta);
                }
            }
        }
        complete
    }
}
#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn mount_parser_refuses_remote_ancestor_bind_crossing_escaped_names_and_unknown() {
        let m = MountGuard::parse(
            "1 0 8:1 / / rw - ext4 /dev/fake rw\n2 1 0:1 / /home/u/remote\\040drive rw - fuse.rclone none rw\n3 2 8:1 / /home/u/remote\\040drive/local rw - ext4 /dev/fake rw\n4 1 8:1 /bind /home/u/bind rw - ext4 /dev/fake rw\n5 1 0:5 / /other rw - nfs none rw",
        );
        let p = Path::new("/home/u");
        assert!(m.mount(p).is_some());
        assert!(m.mount(Path::new("/home/u/remote drive/local/x")).is_none());
        assert!(m.mount(Path::new("/other")).is_none());
        assert!(!m.same_mount(p, Path::new("/home/u/bind/x")));
        assert!(m.mount(Path::new("/home/u/../x")).is_none());
        assert!(MountGuard::parse("").mount(p).is_none());
    }
    #[test]
    fn accepts_only_a_single_proven_local_stack() {
        let m = MountGuard::parse(
            "1 0 8:1 / / rw - ext4 /dev/fake rw\n2 1 0:1 / /tmp ro - tmpfs tmpfs rw\n3 2 0:2 / /tmp rw - tmpfs tmpfs rw",
        );
        assert_eq!(m.mount(Path::new("/tmp/example")).map(|x| x.id), Some(3));
        let fork = MountGuard::parse(
            "1 0 8:1 / / rw - ext4 /dev/fake rw\n2 1 0:1 / /tmp ro - tmpfs tmpfs rw\n3 1 0:2 / /tmp rw - tmpfs tmpfs rw",
        );
        assert!(fork.mount(Path::new("/tmp/example")).is_none());
        let remote = MountGuard::parse(
            "1 0 8:1 / / rw - ext4 /dev/fake rw\n2 1 0:1 / /tmp rw - fuse.rclone none rw\n3 2 0:2 / /tmp rw - tmpfs tmpfs rw",
        );
        assert!(remote.mount(Path::new("/tmp/example")).is_none());
        let unknown = MountGuard::parse(
            "1 0 8:1 / / rw - ext4 /dev/fake rw\n2 1 0:1 / /tmp rw - unknown none rw\n3 2 0:2 / /tmp rw - tmpfs tmpfs rw",
        );
        assert!(unknown.mount(Path::new("/tmp/example")).is_none());
        let cycle = MountGuard::parse(
            "1 0 8:1 / / rw - ext4 /dev/fake rw\n2 3 0:1 / /tmp rw - tmpfs tmpfs rw\n3 2 0:2 / /tmp rw - tmpfs tmpfs rw",
        );
        assert!(cycle.mount(Path::new("/tmp/example")).is_none());
    }
    #[test]
    fn no_symlink_ancestors_and_bounded_dirs() {
        let tmp = tempfile::tempdir().unwrap();
        let root = tmp.path().join("root");
        fs::create_dir(&root).unwrap();
        let outside = tmp.path().join("outside");
        fs::create_dir(&outside).unwrap();
        fs::write(outside.join("secret.txt"), "synthetic").unwrap();
        fs::write(root.join("visible.txt"), "synthetic").unwrap();
        std::os::unix::fs::symlink(&outside, root.join("link")).unwrap();
        let m = MountGuard::current();
        assert!(m.metadata(&root.join("link/secret.txt")).is_none());
        let mut names = Vec::new();
        let _ = m.walk(
            &[root.clone()],
            8,
            100,
            |_| true,
            |p, _| names.push(p.file_name().unwrap().to_owned()),
        );
        assert_eq!(names, [OsStr::new("visible.txt")]);
        assert!(!m.walk(&[root], 8, 1, |_| true, |_, _| {}));
    }
}
