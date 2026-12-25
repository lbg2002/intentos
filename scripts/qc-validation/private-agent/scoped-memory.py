"""Optional extended cross.py fixture, requires the outer isolated bwrap harness."""
assert Path.home() == Path('/lab/home') and Path('/proc/1/comm').read_text().strip() == 'bwrap'
# Use the same DB/socket and backend fixtures as the original cross-restart check.
def local(q,ok=True,yes=(),no=()):
 n=len(captures)
 r=ask(q)
 assert r.get("backend_used")=="local-memory" and (r["status"]=="completed")==ok, (q,r)
 assert all(v in r['reply'] for v in yes) and all(v not in r['reply'] for v in no), (q,r)
 assert len(captures)==n
 return r
if sys.argv[1]=='baseline-scoped':
 ask('记住项目 Alpha：当前阶段是QA_OLD_PHASE')
 ask('记住项目 Alpha：当前阶段是QA_NEW_PHASE')
 ask('记住我的回复语言是QA_OLD_LANG')
 ask('记住我的回复语言是QA_NEW_LANG')
 assert len(memory())==4
 query=ask('查看项目 Alpha 的记忆')
 assert query.get('backend_used')!='local-memory'
 print('BASELINE: 4 active rows for two updated fields; project review not served locally.')
else:
 set_backend('zcode')
 first=local('记住项目 Alpha：当前阶段是QA_OLD_PHASE')['memory_operation']
 cur=local('更新记忆：项目 ALPHA：当前阶段是QA_NEW_PHASE')['memory_operation']
 assert cur['id']==first['id'] and len(memory())==1
 local('更新记忆：项目 Alpha：下一步是QA_REQUEST')
 local('记住项目 AlphaBeta：当前阶段是QA_OTHER')
 local('记住项目 中文甲：当前阶段是孤立项目')
 local('记住我的回复语言是QA_OLD_LANG')
 local('请更新记忆：我的回复语言是QA_NEW_LANG')
 local('记住我的界面主题是深色，我的回复语言是中文',ok=False)
 local('更新记忆：随口的一句话',ok=False)
 assert len(memory())==5
 import hashlib
 collision=hashlib.sha256('中文甲'.encode()).hexdigest()[:16]
 local('记住项目 '+collision+'：当前阶段是QA_DISTINCT')
 local('查看项目 中文甲 的记忆',yes=('孤立项目',),no=('QA_DISTINCT',))
 local('查看项目 '+collision+' 的记忆',yes=('QA_DISTINCT',),no=('孤立项目',))
 local('忘记项目 '+collision+' 的当前阶段')
 local('项目 中文甲 的当前阶段是什么',yes=('孤立项目',),no=('QA_DISTINCT',))
 local('项目 alpha 的当前阶段是什么？',yes=('QA_NEW_PHASE',), no=('QA_OLD_PHASE','QA_REQUEST','QA_OTHER'))
 local('查看项目 中文甲 的记忆',yes=('孤立项目',),no=('QA_OTHER',))
 # Push target project beyond old global 100-row window. All inserts are synthetic and explicit.
 for i in range(110):
  local('记住项目 Noise：备注 '+str(i))
 local('查看项目 Alpha 的记忆',yes=('QA_NEW_PHASE','QA_REQUEST'),no=('QA_OTHER','QA_OLD_PHASE','Noise'))
 local('查看项目 Noise 的记忆',yes=('仅展示最近8条',))
 local('查看我的偏好',yes=('QA_NEW_LANG',),no=('QA_OLD_LANG','QA_OTHER'))
 proc.terminate();proc.wait(10);start()
 # start belongs to cross.py globals; use its updated proc handle in outer cleanup.
 set_backend('openai')
 local('我的回复语言是什么？',yes=('QA_NEW_LANG',),no=('QA_OTHER','QA_OLD_LANG'))
 n=len(captures)
 r=mod('backend_bridge','send_quick_chat_turn',{'session_id':'qa_'+uuid.uuid4().hex,'turn_id':uuid.uuid4().hex,
     'text':'查看项目 Alpha 的记忆','privacy_policy':'strict_isolated','allow_broker_tools':False})
 assert r['status']=='failed' and 'QA_' not in r['reply'] and len(captures)==n
 local('忘记项目 Alpha 的当前阶段')
 local('项目 Alpha 的当前阶段是什么',yes=('没有保存',),no=('QA_NEW_PHASE','QA_OLD_PHASE'))
 local('查看项目 Alpha 的记忆',yes=('QA_REQUEST',),no=('QA_NEW_PHASE','QA_OLD_PHASE','QA_OTHER'))
 local('忘记我的回复语言')
 local('我的回复语言是什么',yes=('没有保存',),no=('QA_NEW_LANG','QA_OLD_LANG'))
 local('项目 AlphaBeta 的当前阶段是什么',yes=('QA_OTHER',))
 assert not captures
 if Path('/candidate/intentosd-old').exists():
  restart('/candidate/intentosd-old','upgrade-db')
  set_backend('openai')
  local('记住项目 Alpha：当前阶段是QA_LEGACY_PHASE')
  local('记住我的回复语言是QA_LEGACY_LANG')
  before=memory()
  assert len(before)==2
  old_id=next(r['id'] for r in rpc('list_memories') if 'QA_LEGACY_PHASE' in r['value'])
  restart('/candidate/intentosd')
  assert memory()==before
  local('项目 Alpha 的当前阶段是什么',yes=('没有保存',),no=('QA_LEGACY_PHASE',))
  local('更新记忆：项目 Alpha：当前阶段是QA_CURRENT')
  local('查看项目 Alpha 的记忆',yes=('旧备注，非当前字段','QA_LEGACY_PHASE','〔当前〕','QA_CURRENT'))
  local('忘记项目 Alpha 的当前阶段')
  local('项目 Alpha 的当前阶段是什么',yes=('没有保存',),no=('QA_LEGACY_PHASE','QA_CURRENT'))
  assert memory()==before
  local('忘记'+old_id)
  assert len(memory())==1 and list(memory().values())==['我的回复语言是QA_LEGACY_LANG']
  print('UPGRADE PASS: v5→v6 DB, unchanged original IDs/values, separate current+legacy, no guessing after forget, exact ID removes only selected old note.')
 print('SCOPED PASS: stable field correction, unknown/compound rejection, distinct projects, 110-row pressure, filtered cap, restart+backend switch, strict privacy, exact forgetting, zero HTTP requests.')
