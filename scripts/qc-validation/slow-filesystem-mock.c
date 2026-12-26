#define _GNU_SOURCE
#include <dirent.h>
#include <dlfcn.h>
#include <fcntl.h>
#include <string.h>
#include <time.h>
#include <unistd.h>
#include <stdatomic.h>
static atomic_int hit;
DIR *opendir(const char *name) {
    DIR *(*real_fn)(const char *)=dlsym(RTLD_NEXT,"opendir");
    if (strcmp(name,"/qa-home/slow-drive")==0 && atomic_exchange(&hit,1)==0) {
        int fd=open("/qa-fixture/blocked-marker",O_CREAT|O_WRONLY|O_CLOEXEC,0600);
        if(fd>=0){(void)write(fd,"synthetic-block\n",16);close(fd);}
        struct timespec left={20,0};
        while(nanosleep(&left,&left)!=0) {}
    }
    return real_fn(name);
}
