"""Apply the ReSukiSU manual hooks and Samsung ABI/blocker tweaks to the kernel tree."""

import re
import stat
from pathlib import Path

def read(path):
    p = Path(path)
    if not p.exists():
        return None
    return p.read_text(errors="ignore")

def make_writable(path):
    p = Path(path)
    try:
        p.chmod(p.stat().st_mode | stat.S_IWUSR | stat.S_IRUSR)
    except Exception as e:
        print(f"WARN could not chmod {path}: {e}")

def write(path, data):
    make_writable(path)
    Path(path).write_text(data)

def insert_before_literal(path, needle, block, tag, required=True):
    s = read(path)
    if s is None:
        msg = f"missing file: {path}"
        if required:
            raise SystemExit(msg)
        print("optional skip:", msg)
        return False

    if tag in s:
        print(f"already patched: {path} [{tag}]")
        return True

    if needle not in s:
        msg = f"marker not found in {path}: {needle!r}"
        if required:
            raise SystemExit(msg)
        print("optional skip:", msg)
        return False

    write(path, s.replace(needle, block + needle, 1))
    print(f"patched: {path} [{tag}]")
    return True

def replace_literal(path, old, new, tag, required=True):
    s = read(path)
    if s is None:
        msg = f"missing file: {path}"
        if required:
            raise SystemExit(msg)
        print("optional skip:", msg)
        return False

    if tag in s:
        print(f"already patched: {path} [{tag}]")
        return True

    if old not in s:
        msg = f"marker not found in {path}: {old[:120]!r}"
        if required:
            raise SystemExit(msg)
        print("optional skip:", msg)
        return False

    write(path, s.replace(old, new, 1))
    print(f"patched: {path} [{tag}]")
    return True

def re_patch(path, pattern, repl, tag, required=True, flags=re.S):
    s = read(path)
    if s is None:
        msg = f"missing file: {path}"
        if required:
            raise SystemExit(msg)
        print("optional skip:", msg)
        return False

    if tag in s:
        print(f"already patched: {path} [{tag}]")
        return True

    new, n = re.subn(pattern, repl, s, count=1, flags=flags)
    if n == 0:
        msg = f"regex marker not found in {path}: {pattern[:120]!r}"
        if required:
            raise SystemExit(msg)
        print("optional skip:", msg)
        return False

    write(path, new)
    print(f"patched: {path} [{tag}]")
    return True

# Required documented manual hooks: stat, execve/execveat, faccessat, reboot.

insert_before_literal(
    "fs/stat.c",
    "#if !defined(__ARCH_WANT_STAT64) || defined(__ARCH_WANT_SYS_NEWFSTATAT)",
    '''#ifdef CONFIG_KSU_MANUAL_HOOK
/* ReSukiSU manual hook: stat externs */
__attribute__((hot))
extern int ksu_handle_stat(int *dfd, const char __user **filename_user,
                           int *flags);
extern void ksu_handle_newfstat_ret(unsigned int *fd,
                                    struct stat __user **statbuf_ptr);
#if defined(__ARCH_WANT_STAT64) || defined(__ARCH_WANT_COMPAT_STAT64)
extern void ksu_handle_fstat64_ret(unsigned long *fd,
                                   struct stat64 __user **statbuf_ptr);
#endif
#endif

''',
    "ReSukiSU manual hook: stat externs",
    required=True,
)

re_patch(
    "fs/stat.c",
    r'(\n\s*int error;\n\n)(\s*error = vfs_fstatat\(dfd, filename, &stat, flag\);)',
    r'\1#ifdef CONFIG_KSU_MANUAL_HOOK\n\t/* ReSukiSU manual hook: stat path */\n\tksu_handle_stat(&dfd, &filename, &flag);\n#endif\n\2',
    "ReSukiSU manual hook: stat path",
    required=True,
)

re_patch(
    "fs/stat.c",
    r'(\n\s*if \(!error\)\n\s*error = cp_new_stat\(&stat, statbuf\);\n\n)(\s*return error;)',
    r'\1#ifdef CONFIG_KSU_MANUAL_HOOK\n\t/* ReSukiSU manual hook: newfstat ret */\n\tksu_handle_newfstat_ret(&fd, &statbuf);\n#endif\n\2',
    "ReSukiSU manual hook: newfstat ret",
    required=False,
)

# NOTE:
# Do NOT blindly inject ksu_handle_fstat64_ret() here.
# Samsung's fs/stat.c has cp_new_stat64() paths where the syscall
# variable is dfd, not fd, which caused:
#   fs/stat.c: error: use of undeclared identifier 'fd'
# The core required stat hook above is kept; fstat64-ret is skipped
# unless you hand-patch the exact SYSCALL_DEFINE2(fstat64) body.

re_patch(
    "fs/exec.c",
    r'(static int do_execve\(struct filename \*filename,)',
    r'#ifdef CONFIG_KSU_MANUAL_HOOK\n/* ReSukiSU manual hook: execveat extern */\n__attribute__((hot))\nextern int ksu_handle_execveat(int *fd, struct filename **filename_ptr,\n                               void *argv, void *envp, int *flags);\n#endif\n\n\1',
    "ReSukiSU manual hook: execveat extern",
    required=True,
)

re_patch(
    "fs/exec.c",
    r'(\n\s*struct user_arg_ptr argv = \{ \.ptr\.native = __argv \};\n\s*struct user_arg_ptr envp = \{ \.ptr\.native = __envp \};\n)(\s*return do_execveat_common\(AT_FDCWD, filename, argv, envp, 0\);)',
    r'\1#ifdef CONFIG_KSU_MANUAL_HOOK\n\t/* ReSukiSU manual hook: do_execve */\n\tint ksu_fd = AT_FDCWD;\n\tint ksu_flags = 0;\n\tksu_handle_execveat(&ksu_fd, &filename, &argv, &envp, &ksu_flags);\n\treturn do_execveat_common(ksu_fd, filename, argv, envp, ksu_flags);\n#endif\n\2',
    "ReSukiSU manual hook: do_execve",
    required=True,
)

re_patch(
    "fs/exec.c",
    r'(\n\s*struct user_arg_ptr envp = \{ \.ptr\.native = __envp \};\n\n)(\s*return do_execveat_common\(fd, filename, argv, envp, flags\);)',
    r'\1#ifdef CONFIG_KSU_MANUAL_HOOK\n\t/* ReSukiSU manual hook: do_execveat */\n\tksu_handle_execveat(&fd, &filename, &argv, &envp, &flags);\n#endif\n\2',
    "ReSukiSU manual hook: do_execveat",
    required=True,
)

re_patch(
    "fs/exec.c",
    r'(\n\s*struct user_arg_ptr envp = \{\n\s*\.is_compat = true,\n\s*\.ptr\.compat = __envp,\n\s*\};\n)(\s*return do_execveat_common\(AT_FDCWD, filename, argv, envp, 0\);)',
    r'\1#ifdef CONFIG_KSU_MANUAL_HOOK\n\t/* ReSukiSU manual hook: compat_do_execve */\n\tint ksu_fd = AT_FDCWD;\n\tint ksu_flags = 0;\n\tksu_handle_execveat(&ksu_fd, &filename, &argv, &envp, &ksu_flags);\n\treturn do_execveat_common(ksu_fd, filename, argv, envp, ksu_flags);\n#endif\n\2',
    "ReSukiSU manual hook: compat_do_execve",
    required=False,
)

re_patch(
    "fs/exec.c",
    r'(\n\s*struct user_arg_ptr envp = \{\n\s*\.is_compat = true,\n\s*\.ptr\.compat = __envp,\n\s*\};\n\n)(\s*return do_execveat_common\(fd, filename, argv, envp, flags\);)',
    r'\1#ifdef CONFIG_KSU_MANUAL_HOOK\n\t/* ReSukiSU manual hook: compat_do_execveat */\n\tksu_handle_execveat(&fd, &filename, &argv, &envp, &flags);\n#endif\n\2',
    "ReSukiSU manual hook: compat_do_execveat",
    required=False,
)

insert_before_literal(
    "fs/open.c",
    "static long do_faccessat(int dfd, const char __user *filename, int mode, int flags)",
    '''#ifdef CONFIG_KSU_MANUAL_HOOK
/* ReSukiSU manual hook: faccessat extern */
__attribute__((hot))
extern int ksu_handle_faccessat(int *dfd, const char __user **filename_user,
                                int *mode, int *flags);
#endif

''',
    "ReSukiSU manual hook: faccessat extern",
    required=True,
)

re_patch(
    "fs/open.c",
    r'(\n\s*const struct cred \*old_cred = NULL;\n\n)(\s*if \(mode & ~S_IRWXO\))',
    r'\1#ifdef CONFIG_KSU_MANUAL_HOOK\n\t/* ReSukiSU manual hook: do_faccessat */\n\tksu_handle_faccessat(&dfd, &filename, &mode, &flags);\n#endif\n\2',
    "ReSukiSU manual hook: do_faccessat",
    required=True,
)

insert_before_literal(
    "kernel/reboot.c",
    "SYSCALL_DEFINE4(reboot, int, magic1, int, magic2, unsigned int, cmd,",
    '''#ifdef CONFIG_KSU_MANUAL_HOOK
/* ReSukiSU manual hook: reboot extern */
extern int ksu_handle_sys_reboot(int magic1, int magic2, unsigned int cmd,
                                 void __user **arg);
#endif

''',
    "ReSukiSU manual hook: reboot extern",
    required=True,
)

re_patch(
    "kernel/reboot.c",
    r'(\n\s*char buffer\[256\];\n\s*int ret = 0;\n\n)(\s*/\* We only trust the superuser with rebooting the system\. \*/)',
    r'\1#ifdef CONFIG_KSU_MANUAL_HOOK\n\t/* ReSukiSU manual hook: sys_reboot */\n\tksu_handle_sys_reboot(magic1, magic2, cmd, &arg);\n#endif\n\2',
    "ReSukiSU manual hook: sys_reboot",
    required=True,
)

# Optional documented/related hooks. Best-effort only.

insert_before_literal(
    "drivers/input/input.c",
    "void input_event(struct input_dev *dev,",
    '''#ifdef CONFIG_KSU_MANUAL_HOOK
/* ReSukiSU manual hook: input externs */
extern bool ksu_input_hook __read_mostly;
extern int ksu_handle_input_handle_event(unsigned int *type,
                                         unsigned int *code, int *value);
#endif

''',
    "ReSukiSU manual hook: input externs",
    required=False,
)

re_patch(
    "drivers/input/input.c",
    r'(void input_event\(struct input_dev \*dev,.*?\{\n\s*unsigned long flags;\n\n)',
    r'\1#ifdef CONFIG_KSU_MANUAL_HOOK\n\t/* ReSukiSU manual hook: input_event */\n\tif (unlikely(ksu_input_hook))\n\t\tksu_handle_input_handle_event(&type, &code, &value);\n#endif\n',
    "ReSukiSU manual hook: input_event",
    required=False,
)

insert_before_literal(
    "kernel/sys.c",
    "long __sys_setresuid(uid_t ruid, uid_t euid, uid_t suid)",
    '''#ifdef CONFIG_KSU_MANUAL_HOOK
/* ReSukiSU manual hook: setresuid extern */
extern int ksu_handle_setresuid(uid_t ruid, uid_t euid, uid_t suid);
#endif

''',
    "ReSukiSU manual hook: setresuid extern",
    required=False,
)

re_patch(
    "kernel/sys.c",
    r'(long __sys_setresuid\(uid_t ruid, uid_t euid, uid_t suid\)\n\{.*?kuid_t kruid, keuid, ksuid;\n\s*bool ruid_new, euid_new, suid_new;\n\n)',
    r'\1#ifdef CONFIG_KSU_MANUAL_HOOK\n\t/* ReSukiSU manual hook: __sys_setresuid */\n\t(void)ksu_handle_setresuid(ruid, euid, suid);\n#endif\n',
    "ReSukiSU manual hook: __sys_setresuid",
    required=False,
)

insert_before_literal(
    "fs/read_write.c",
    "SYSCALL_DEFINE3(read, unsigned int, fd, char __user *, buf, size_t, count)",
    '''#ifdef CONFIG_KSU_MANUAL_HOOK
/* ReSukiSU manual hook: sys_read externs */
extern bool ksu_init_rc_hook __read_mostly;
extern __attribute__((cold)) int ksu_handle_sys_read(unsigned int fd,
                char __user **buf_ptr, size_t *count_ptr);
#endif

''',
    "ReSukiSU manual hook: sys_read externs",
    required=False,
)

re_patch(
    "fs/read_write.c",
    r'(SYSCALL_DEFINE3\(read, unsigned int, fd, char __user \*, buf, size_t, count\)\n\{\n)\s*return ksys_read\(fd, buf, count\);',
    r'\1#ifdef CONFIG_KSU_MANUAL_HOOK\n\t/* ReSukiSU manual hook: sys_read body */\n\tif (unlikely(ksu_init_rc_hook))\n\t\tksu_handle_sys_read(fd, &buf, &count);\n#endif\n\treturn ksys_read(fd, buf, count);',
    "ReSukiSU manual hook: sys_read body",
    required=False,
)

# Optional SELinux exports.
replace_literal(
    "security/selinux/ss/services.c",
    "static DEFINE_RWLOCK(policy_rwlock);",
    "DEFINE_RWLOCK(policy_rwlock); /* ReSukiSU optional: policy_rwlock export */",
    "ReSukiSU optional: policy_rwlock export",
    required=False,
)

replace_literal(
    "security/selinux/hooks.c",
    "static struct security_operations selinux_ops",
    "struct security_operations selinux_ops /* ReSukiSU optional: selinux_ops export */",
    "ReSukiSU optional: selinux_ops export",
    required=False,
)

replace_literal(
    "security/selinux/selinuxfs.c",
    "static DEFINE_MUTEX(sel_mutex);",
    "DEFINE_MUTEX(sel_mutex); /* ReSukiSU optional: sel_mutex export */",
    "ReSukiSU optional: sel_mutex export",
    required=False,
)

print("ReSukiSU documented manual integration patcher finished.")
