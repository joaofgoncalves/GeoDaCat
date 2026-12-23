#!/bin/sh
# Before the files change or go. The programs of other users are asked in good order as well.
if [ -x /opt/geodacat/geodacat ]; then
    /opt/geodacat/geodacat --quit-for-everyone || true
fi
exit 0
