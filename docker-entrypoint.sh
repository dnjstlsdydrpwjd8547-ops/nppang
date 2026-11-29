#!/bin/sh
# 이전 이미지가 root로 만든 파일이 볼륨에 남아 있어도 앱 사용자(uid 1000)가 쓸 수 있게 한 뒤 권한을 내린다.
set -e
chown -R 1000:1000 /app/data
exec setpriv --reuid=1000 --regid=1000 --init-groups "$@"
