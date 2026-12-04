# 霓虹研究所 Threads 自動發佈

- 每晚香港時間 8:00–11:30pm 每 30 分鐘行一次，到咗 `schedule.json` 入面嗰日嘅時間就出 post（每日只出一次，記錄喺 `posted.json`）。
- 出錯 GitHub 會 email 通知 repo 擁有人（Actions 失敗通知）。
- 手動出某一日：Actions › Threads daily post › Run workflow › day 填數字。
- 測驗上線：將 `schedule.json` 嘅 `quiz_live` 改做 `true`，Day 11/12 就用 A 版。
- Token 有效 60 日（約 2027 年 2 月初到期），到期前要 refresh。
- Threads 投票只可以放喺純文字 post，所以 Day 5、Day 9 嘅投票會喺第一個留言出。
