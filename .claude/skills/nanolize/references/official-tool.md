# 官方 nanolize CLI 與外掛

適用於整個 repo 的重寫：它會建立功能樹、凍結原版行為、在隔離的 worktree 由新的 agent 重寫，再對照原版檢查並產生報告。以下依 commit `ea6433f` 的文件整理；選項若不符，以 `nanolize <子指令> --help` 和官方 README 為準。

## 啟動前告知使用者

- 會啟動多個模型工作階段並計費。取得明確同意後才啟動。
- 會執行目標 repo 的測試與建置指令。
- 目標必須是已提交、沒有未提交變更的 Git checkout。不要替使用者 stash 或 commit。
- 互動模式要在本機瀏覽器的頁面按 Submit。遠端或雲端工作階段打不開該頁，較適合在使用者自己的電腦執行。
- 不修改使用者目前的 checkout 與分支；執行狀態預設放在旁邊的 `nanolize-runs/<repo>/`。

## 安裝

需要 Python 3.11+ 與 Git。在 Linux 上以 Claude Code 執行時，預設還需要 bubblewrap（`bwrap`）。

```bash
uv tool install --python 3.12 git+https://github.com/NVlabs/nanolize.git
claude plugin marketplace add https://github.com/NVlabs/nanolize.git && claude plugin install nanolize@nanolize
nanolize doctor <repo>
```

`doctor` 回報 `blocked` 時，看 `items` 裡哪幾項不是 `ready`，先處理再啟動。

## 啟動（在 Claude Code 輸入）

```text
/nanolize:nanolize <repo>                           # 互動選擇要保留的功能
/nanolize:nanolize <repo> scope=all unattended=on   # 保留全部功能，無人值守
/nanolize:nanolize <repo> product=video             # 用程式產生影片的 repo，對照畫面與聲音
```

預設只選「核心功能」及其相依；使用者說「功能都不能少」時要用 `scope=all`。

| 選項 | 預設 | 用途 |
|---|---|---|
| `performance=on` | off | 以專案自己宣稱的效能為準做比較；未開啟就完全不量效能 |
| `parallel=on` | off | 同時跑更多 agent |
| `model=`、`effort=` | 依 agent | 指定模型與推理強度 |

## 唯讀指令

不需啟動重寫工作，也不呼叫模型：

```bash
nanolize inspect <repo>        # 靜態盤點
nanolize count-tokens <路徑>   # 計算原始碼與設定的 token；加 --json 看完整清單
```

## 停止

單一工作用執行頁面上的 Cancel run。`nanolize stop` 會連同這台機器上其他進行中的工作一起取消，先用 `nanolize stop --dry-run` 看影響範圍並讓使用者確認。

## 看結果

狀態 `delivered_with_failures` 或 `completed_with_gaps` 不是全部通過，要把未通過的測試與缺口列給使用者。合併結果分支由使用者決定，nanolize 不會自動合併。
