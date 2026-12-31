# SPDX-FileCopyrightText: Copyright (c) 2026 NVIDIA CORPORATION & AFFILIATES. All rights reserved.
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
# http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.
#
# SPDX-License-Identifier: Apache-2.0

"""Open upload sources without following symlinks."""

import ctypes
import errno
import logging
import os
import platform
import stat
import sys
from typing import Iterator


# Linux UAPI: asm/unistd.h and linux/openat2.h (x86_64 and aarch64).
_SYS_OPENAT2 = 437
_RESOLVE_NO_SYMLINKS = 0x04
_AT_FDCWD = -100

if sys.platform == 'linux':
    _syscall = ctypes.CDLL(None, use_errno=True).syscall
    _syscall.restype = ctypes.c_long


class _OpenHow(ctypes.Structure):
    _fields_ = [('flags', ctypes.c_uint64), ('mode', ctypes.c_uint64),
                ('resolve', ctypes.c_uint64)]


def _open_at(path: str, flags: int) -> int:
    """Open one component at a time on Linux kernels without openat2."""
    directory_flags = os.O_PATH | os.O_DIRECTORY | os.O_NOFOLLOW
    *parents, name = path.split('/')
    directory = os.open('/' if path.startswith('/') else '.', directory_flags)
    try:
        for part in parents:
            if part and part != '.':
                child = os.open(part, directory_flags, dir_fd=directory)
                os.close(directory)
                directory = child
        if path and not name:
            name = '.'
        return os.open(name, flags | os.O_NOFOLLOW, dir_fd=directory)
    finally:
        os.close(directory)


def _open(path: str, flags: int) -> int:
    # Check every component again when a worker opens a file or retries a transfer.
    if '\0' in path or '..' in path.split('/'):
        raise PermissionError(errno.EACCES, 'Invalid upload path', path)
    if sys.platform == 'darwin' and hasattr(os, 'O_NOFOLLOW_ANY'):
        return os.open(path, flags | os.O_NOFOLLOW_ANY)
    if sys.platform != 'linux' or platform.machine() not in ('x86_64', 'aarch64'):
        raise OSError(errno.ENOTSUP, 'Upload requires no-symlink support', path)

    how = _OpenHow(flags | os.O_CLOEXEC, 0, _RESOLVE_NO_SYMLINKS)
    fd = _syscall(
        ctypes.c_long(_SYS_OPENAT2), ctypes.c_int(_AT_FDCWD),
        ctypes.c_char_p(os.fsencode(path)), ctypes.byref(how),
        ctypes.c_size_t(ctypes.sizeof(how)),
    )
    if fd < 0:
        error = ctypes.get_errno()
        if error == errno.ENOSYS:
            return _open_at(path, flags)
        raise OSError(error, os.strerror(error), path)
    return fd


def opener(path: str, flags: int) -> int:
    """Open output files without following symlinks, including on retries."""
    fd = _open(path, flags | os.O_NONBLOCK)
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise OSError(errno.EINVAL, 'Expected a regular output file', path)
        return fd
    except BaseException:
        os.close(fd)
        raise


def source_stat(path: str) -> os.stat_result:
    fd = _open(path, os.O_RDONLY | os.O_NONBLOCK)
    try:
        return os.fstat(fd)
    finally:
        os.close(fd)


def walk(path: str) -> Iterator[tuple[str, int]]:
    """Walk one source directory, skipping links and non-regular files."""
    pending = [path]
    while pending:
        directory = pending.pop()
        fd = _open(directory, os.O_RDONLY | os.O_DIRECTORY)
        try:
            with os.scandir(fd) as entries:
                for entry in sorted(entries, key=lambda item: item.name):
                    filename = os.path.join(directory, entry.name)
                    info = entry.stat(follow_symlinks=False)
                    if stat.S_ISDIR(info.st_mode):
                        pending.append(filename)
                    elif stat.S_ISREG(info.st_mode):
                        yield filename, info.st_size
                    else:
                        logging.getLogger(__name__).warning(
                            'Skipping non-regular output %s', filename,
                        )
        finally:
            os.close(fd)
