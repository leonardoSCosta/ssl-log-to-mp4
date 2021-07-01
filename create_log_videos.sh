#!/usr/bin/sh
echo "Create videos"
while read name; do
  ./src/LogConverter.py -f "$name"
done <log_list.txt
