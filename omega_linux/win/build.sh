#!/bin/sh
# Build omega-voice-pipe.exe (see the comment at the top of omega-voice-pipe.c) with Zig's C compiler, fetched by uv.
# The built .exe is kept in the repository, so nobody installing omega-linux needs a compiler.
set -e
cd "$(dirname "$0")"
uv run --no-project --with ziglang==0.17.1 python -m ziglang cc -target x86_64-windows-gnu -O2 -municode -Wl,--subsystem,windows \
    -o omega-voice-pipe.exe omega-voice-pipe.c -lws2_32 -lshell32
rm -f omega-voice-pipe.pdb omega-voice-pipe.lib
echo "built $(pwd)/omega-voice-pipe.exe"
