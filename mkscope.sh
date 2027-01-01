#!/bin/sh
# Builds the cscope database of every C and C++ file below this folder.
find . \( -name '*.c' -o -name '*.cpp' -o -name '*.cc' -o -name '*.ic' -o -name '*.h' -o -name '*.hpp' -o -name '*.s' -o -name '*.S' \) -print |
    sed 's/.*/"&"/' > cscope.files # quotes, since some folder names have spaces
cscope -b -q -k
