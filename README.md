# 霓虹研究所 Threads 自動發佈

- 每日 post（id `D01`–`D12`）：晚上 8:30 / 9:00pm（香港時間）；試水 post（id `X01`…）：中午 12:30pm。
- GitHub cron 可能遲 5–30 分鐘；每個 id 只會出一次（記錄喺 `posted.json`，連 type 方便之後比較）。試水 post 遲過 3 個鐘就跳過。
- 出錯 GitHub 會 email 通知 repo 擁有人。
- 手動出某個 post：Actions › Threads daily post › Run workflow › id 填例如 `X03`。
- 測驗上線：將 `schedule.json` 嘅 `quiz_live` 改做 `true`，Day 11/12 就用 A 版。
- Token 有效 60 日（約 2027 年 2 月 2 日到期），到期前要更新。
- Threads 投票只可以放喺純文字 post：Day 5、Day 9 嘅投票喺第一個留言出；試水 post 係純文字，投票直接喺 post 度。
