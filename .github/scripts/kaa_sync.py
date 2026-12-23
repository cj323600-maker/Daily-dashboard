#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""개인 게시 저장소(Daily-dashboard 등)의 index.html을 KAA 워크스페이스 저장소(kaa-dash-daliy 등)로 옮긴다.

사용: python3 kaa_sync.py <새 게시본 index.html> <워크스페이스 저장소의 index.html(덮어씀)>

- 글자 · 숫자는 새 게시본 그대로 쓴다.
- 워크스페이스 저장소에 개발 담당자가 넣어 둔 것 두 가지는 지금 파일에서 읽어 그대로 옮긴다.
  ① 제목 줄의 "KAA Workspace용" 표시  ② 맨 끝의 워크스페이스 왼쪽 메뉴 연동 스크립트
  ③ <!--이름-->…<!--/이름--> 로 감싼 워크스페이스 전용 블록(KEEP 목록, 예: 주보의 DB 집계 칸 DBPANEL)
- 옮긴 뒤 검사: 추가분을 빼면 새 게시본과 한 글자도 다르지 않아야 하고,
  "KAA Workspace" 낱말 수가 이전 파일과 같아야 한다(추가분이 빠지면 멈춤, 파일은 건드리지 않음).
"""
import re
import sys

BADGE = re.compile(r'\s*<span\b[^>]*>KAA Workspace용</span>')
TAIL = re.compile(r'\n?<script>\s*/\* KAA Workspace 안에.*?</script>', re.S)
KEEP = ['DBPANEL']   # 워크스페이스 저장소에만 있는 블록 이름. 새 블록이 생기면 여기에 더한다.
H1 = re.compile(r'(<div class="topbar"><div><h1>.*?)(</h1>)', re.S)


def merge(src, cur):
    """src = 새 게시본, cur = 워크스페이스 저장소의 지금 파일. 돌려주는 값 = 올릴 파일."""
    if 'KAA Workspace' in src:
        raise SystemExit('새 게시본에 이미 워크스페이스 추가분이 들어 있습니다. 원본 저장소 파일을 확인합니다.')
    out = src
    m = H1.search(cur)
    badge = BADGE.search(m.group(1)) if m else None
    if badge:
        if len(H1.findall(out)) != 1:
            raise SystemExit('새 게시본에서 제목 줄을 찾지 못했습니다(화면 뼈대가 바뀜).')
        out = H1.sub(lambda x: x.group(1) + badge.group(0) + x.group(2), out, count=1)
    tail = TAIL.search(cur)
    if tail:
        if out.count('</body>') != 1:
            raise SystemExit('새 게시본의 </body>가 1개가 아닙니다.')
        out = out.replace('</body>', tail.group(0) + '</body>')
    blocks = []
    for name in KEEP:
        a, b = '<!--%s-->' % name, '<!--/%s-->' % name
        if a in src or b in src:
            raise SystemExit('새 게시본에 워크스페이스 전용 블록(%s)이 들어 있습니다. 원본 저장소 파일을 확인합니다.' % name)
        if cur.count(a) == 0 and cur.count(b) == 0:
            continue
        if cur.count(a) != 1 or cur.count(b) != 1 or cur.find(a) > cur.find(b):
            raise SystemExit('워크스페이스 전용 블록(%s)의 시작 · 끝 표시가 맞지 않습니다.' % name)
        i = cur.find(a)
        if i > 0 and cur[i - 1] == '\n':
            i -= 1
        blocks.append(cur[i:cur.find(b) + len(b)])
    if blocks:
        if out.count('</body>') != 1:
            raise SystemExit('새 게시본의 </body>가 1개가 아닙니다.')
        out = out.replace('</body>', ''.join(blocks) + '</body>')
    # 검사 1: 추가분이 하나도 빠지지 않았는지
    if out.count('KAA Workspace') != cur.count('KAA Workspace'):
        raise SystemExit('워크스페이스 추가분을 다 옮기지 못했습니다(이전 %d곳, 결과 %d곳). 개발 담당자가 넣은 내용이 바뀌었는지 확인합니다.'
                         % (cur.count('KAA Workspace'), out.count('KAA Workspace')))
    # 검사 2: 추가분을 빼면 새 게시본과 같은지
    back = out
    if badge:
        back = back.replace(badge.group(0), '', 1)
    if tail:
        back = back.replace(tail.group(0), '', 1)
    for blk in blocks:
        if out.count(blk) != 1:
            raise SystemExit('워크스페이스 전용 블록을 옮기지 못했습니다.')
        back = back.replace(blk, '', 1)
    if back != src:
        raise SystemExit('옮긴 결과가 새 게시본과 다릅니다.')
    return out, bool(badge), bool(tail), len(blocks)


def main():
    if len(sys.argv) != 3:
        raise SystemExit(__doc__)
    src = open(sys.argv[1], encoding='utf-8').read()
    cur = open(sys.argv[2], encoding='utf-8').read()
    out, b, t, k = merge(src, cur)          # 실패하면 여기서 멈추고 파일은 그대로
    open(sys.argv[2], 'w', encoding='utf-8').write(out)
    print('연동 완료 · 제목 줄 표시 %s · 왼쪽 메뉴 연동 스크립트 %s · 전용 블록 %d개 · %s' %
          ('옮김' if b else '없음', '옮김' if t else '없음', k, '변경 없음' if out == cur else '내용 갱신'))


if __name__ == '__main__':
    main()
