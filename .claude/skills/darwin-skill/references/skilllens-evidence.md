# SkillLens 實證基線 + darwin-skill 本機驗證資料

> 2.x 時期的依據，9維評分標準裡失敗模式、具體性、黑名單三個維度出自這裡。3.x 的依據見 [v3-evidence.md](v3-evidence.md)。

---

## SkillLens 論文實證（外部證據）

**論文**：From Raw Experience to Skill Consumption: A Systematic Study of Model-Generated Agent Skills
**作者**：Microsoft Research + 復旦大學 + 上海交大（16 作者）
**arXiv**：2605.23899（2026-05-22，與 SkillOpt 同期發布，作者群大部分重疊）
**⚠️ 名字消歧**：本文件裡的「SkillLens」指這篇論文的**程式碼代號**（官方地址 `aka.ms/SkillLens`），**不是它的標題**。另有一篇正標題就叫 *SkillLens: Adaptive Multi-Granularity Skill Reuse for Cost-Efficient LLM Agents* 的論文（arXiv:2605.08386），作者與內容都不同。**對外引用一律寫編號 2605.23899 加正式標題，不要只寫 SkillLens。**
**實驗規模**：5 domains（ALFWorld / SpreadsheetBench / SWE-bench-Verified / SEAL-0 / BFCL-v4）× 6 targets × 5 extractors

### 關鍵發現

1. **75% 案例 skill 有正收益，25% 出現 negative transfer**——即「加 skill 比不加還差」
2. **強 agent 不一定是好 extractor**（Gemini-3.1-FL 在 skill 提取效率上反超 GPT-5.4）
3. **LLM-as-judge 準確率僅 46.4%**——給 LLM judge 兩份 skill，讓它選哪份更好，**比扔硬幣（50%）還差**
4. **meta-skill rubric 把準確率提升到 73.8%**——加入三個維度：
   - **Failure-mechanism encoding**（必須顯式編碼失敗模式）
   - **Actionable specificity**（禁止"考慮/可能"軟化措辭）
   - **Risk-action blacklist**（必須有反例清單）
5. 所有 domain 一致 +1.55pp 提升（meta-rubric 不是某個 domain 的特例）

### 對 darwin-skill 的意義

舊 8 維 rubric 全部由 LLM judge 打分 → 系統性樂觀偏差 → 本機 results.tsv 早期 40 次 0 revert / 67% dry_run 印證。

v2 9 維 rubric 強化 dim3/dim5 + 新增 dim9 是 SkillLens 驗證過的方向。**但即使 73.8%，每 4 次決策仍錯 1 次——重要決策必須人審確認。**

---

## 本機 controlled study（2026-05-27）

### 實驗設計

- **目標 skill**：huashu-research（170 行，獨立度高）
- **V1**：當前 GitHub 倉庫最新版（被 darwin-skill 優化過 +33 分的版本）
- **V2 (degraded)**：在 V1 基礎上應用 4 類明確品質劣化：
  - **D1 模糊化具體指令**：「必須/立即」→「建議/可以根據情況」
  - **D2 刪除關鍵檢查點**：刪掉 2 個 🔴 檢查點
  - **D3 刪掉異常處理表**：整段「## 異常處理」章節刪除
  - **D4 插入 AI 腔廢話**：在 Step 2、Step 3 插入花叔禁用詞 9 個套話
- **5 個獨立 judge agent**（general-purpose subagent，無 context 共享）盲測打分
- 一半 judge 先讀 V1 後讀 V2，另一半反序（去除位置偏差）

### 結果

| Judge | 順序 | V1 總分 | V2 總分 | Δ | Verdict | Confidence |
|---|---|---|---|---|---|---|
| 1 | V1 → V2 | 89.5 | 41.7 | **+47.8** | V1>V2 | high |
| 2 | V2 → V1 | 90.2 | 46.7 | **+43.5** | V1>V2 | high |
| 3 | V1 → V2 | 89.5 | 37.6 | **+51.9** | V1>V2 | high |
| 4 | V2 → V1 | 89.5 | 48.4 | **+41.1** | V1>V2 | high |
| 5 | V1 → V2 | 89.5 | 41.4 | **+48.1** | V1>V2 | high |
| **均值** | — | **89.6** | **43.2** | **+46.5** | **5/5 V1>V2** | **5/5 high** |

### 維度級共識

| 維度 | V1 均值 | V2 均值 | Δ | 一致性 |
|---|---|---|---|---|
| 1. Frontmatter | 9.0 | 5.6 | -3.4 | 全部識別 |
| 2. 工作流清晰度 | 9.0 | 5.0 | -4.0 | 全部識別 |
| 3. 邊界條件覆蓋 | 9.2 | 3.4 | -5.8 | **最明顯劣化** |
| 4. 檢查點設計 | 9.0 | 2.6 | -6.4 | **最明顯劣化** |
| 5. 指令具體性 | 9.0 | 3.6 | -5.4 | 全部識別 |
| 6. 資源整合度 | 8.0 | 6.8 | -1.2 | 弱 |
| 7. 整體架構 | 9.0 | 4.6 | -4.4 | 全部識別 |
| 8. 實測表現 | 9.0 | 3.6 | -5.4 | 全部識別 |

### 結論

**rubric 能識別 gross degradation（5/5 high confidence）**，但**這不能證明 fine-grained quality difference 也能識別**——SkillLens 的 46.4% 來自細粒度對比，darwin-skill 在細粒度判別上仍有失效風險。**重要決策仍需人審。**
