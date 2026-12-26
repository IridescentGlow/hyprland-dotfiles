#!/usr/bin/env bash
# 12月26日（土） for the bar
days=(日 月 火 水 木 金 土)
printf '%d月%d日（%s）\n' "$(date +%-m)" "$(date +%-d)" "${days[$(date +%w)]}"
