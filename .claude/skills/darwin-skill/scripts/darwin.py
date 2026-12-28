#!/usr/bin/env python3
"""達爾文.skill 的確定性工具（只用標準庫，不連網，不改被檢查的 skill）。

  check   零 token 體檢：frontmatter、路由、體積、引用可達、安全與可移植性
  new     開工：建工作目錄 W、給原始版拍快照、核對測試集、報出預計用量
  run     備好執行者：拍快照、分發輸入、寫好每個執行者的 prompt 檔案
  review  備好讀評：寫好 9 維讀評的 prompt 檔案
  judge   備好盲評：隨機 A/B、抹掉來歷、寫好每位評委的 prompt 檔案
  tally   計票裁決：按固定規則給出 keep / revert 和維度 8 分數，可順手記進 results.tsv
  restore 把目標 skill 恢復成某一版快照（回滾用，有沒有 git 都一樣）
  pair    只做盲評配對，不寫 prompt（judge 的底層，單獨用時才需要）

腳本只准備材料和計票，不會自己啟動 agent。每個子命令都支援 -h。
"""
import argparse
import json
import os
import random
import re
import shutil
import statistics
import subprocess
import sys
import tempfile
from datetime import datetime
from pathlib import Path

HOME = Path(__file__).resolve().parent.parent
TEST_FILES = ("test-prompts.json", "trigger-tests.json")

SKIP_DIRS = {".git", "node_modules", "_archive", ".trash", "synced", "__pycache__"}
WHEN_CUES = ("use when", "use on", "use for", "when ", "trigger", "觸發", "時用", "時使用", "時就應使用",
             "適用於", "當使用者", "當用戶", "說「", "說\"",
             "触发", "时用", "时使用", "适用于", "当用户", "说「", "说\"",  # 簡體 skill 也要認得
             "cuando", "quand")  # 西語 usar cuando；法語 quand、葡語 quando 都含 quand
SOFT_WORDS = ("可以考慮", "視情況", "根據情況", "彈性處理", "靈活把握", "酌情",
              "可以考虑", "视情况", "根据情况", "灵活把握", "as appropriate", "if needed", "as needed")
RUNTIME_LOCK = re.compile(r"在 ?Claude Code ?[裡里中]|Claude Code skill|Claude Code ?(?:使用者|用戶|用户)|Cursor only|Codex 中|/plugin install\b")
HOME_PATH = re.compile(r"(/Users/(?!you\b|me\b|name\b|xxx\b|username\b|user\b|<)[A-Za-z0-9_.-]+/|/home/(?!user\b|<)[a-z0-9_.-]+/|C:\\Users\\(?!<)[A-Za-z0-9_.-]+\\)")
SECRET = re.compile(r"\b(sk-[A-Za-z0-9_-]{20,}|AKIA[0-9A-Z]{16}|ghp_[A-Za-z0-9]{30,}|xox[bp]-[A-Za-z0-9-]{20,})")
RISKY = re.compile(r"\brm\s+(-[a-z]*\s+)*-[a-z]*(r[a-z]*f|f[a-z]*r)|\brm\s+-r\s+-f|git\s+reset\s+--hard|git\s+clean\s+-[a-z]*f|push\s+(--force|-f)\b"
                   r"|--no-verify|DROP\s+TABLE|shutil\.rmtree|curl[^\n|]*\|\s*(ba)?sh", re.I)
GUARD = ("確認", "确认", "confirm", "禁止", "不要", "不許", "不许", "never", "don't", "do not", "avoid", "禁用", "🔴", "STOP", "CHECKPOINT")
# TODO 只認標記寫法（TODO: / TODO( / 行首列表或註解符後 / 行尾），西語 todo 意為「全部」，常大寫強調
UNFINISHED = re.compile(r"\bTODO(?=\s*[:：(（]|\s*$)|^\s*(?:[-*#>]|//|<!--)\s*TODO\b|\bTBD\b|\bFIXME\b|【待[補补]】")
REF_PATH = re.compile(r"(?<![\w/.-])((?:references|reference|scripts|assets|templates|agents|examples)/[\w./-]+\.[A-Za-z0-9]{1,5})")


def split_frontmatter(text):
    if not text.startswith("---"):
        return None, text
    m = re.search(r"^---\s*$", text[3:], re.M)
    if not m:
        return None, text
    return text[3:3 + m.start()], text[3 + m.end():]


def read_field(fm, key):
    """取頂層標量欄位；支援引號、> / | 塊和縮排續行。"""
    lines = fm.splitlines()
    for i, line in enumerate(lines):
        m = re.match(rf"^{key}:\s*(.*)$", line)
        if not m:
            continue
        val = m.group(1).strip()
        if val[:1] in (">", "|") or val == "":
            block = []
            for nxt in lines[i + 1:]:
                if nxt.strip() and not nxt.startswith((" ", "\t")):
                    break
                block.append(nxt.strip())
            return " ".join(b for b in block if b)
        if len(val) >= 2 and val[0] == val[-1] and val[0] in "\"'":
            return val[1:-1]
        for nxt in lines[i + 1:]:  # 不帶引號的多行標量：縮排的續行接在後面
            if not nxt.strip() or not nxt.startswith((" ", "\t")):
                break
            val += " " + nxt.strip()
        return val
    return None


def check_skill(skill_dir):
    """返回 (錯誤, 警告, 提示) 三個列表和幾項體積數字。"""
    err, warn, info = [], [], []
    path = skill_dir / "SKILL.md"
    text = path.read_text(encoding="utf-8", errors="replace")
    fm, body = split_frontmatter(text)
    body_lines = body.count("\n") + 1
    off = text.count("\n") - body.count("\n")  # 報行號用檔案行號，不用正文相對行號
    stats = {"lines": body_lines, "bytes": len(text.encode("utf-8"))}

    if fm is None:
        err.append("沒有 frontmatter：runtime 讀不到 name 和 description，這個 skill 不會被發現")
        name = desc = None
    else:
        name, desc = read_field(fm, "name"), read_field(fm, "description")
    if fm is not None and not name:
        err.append("frontmatter 缺 name")
    elif name:
        if not re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", name) or len(name) > 64:
            warn.append(f"name「{name}」不符合規範（小寫字母、數字、連字元，≤64 字元）")
        if name != skill_dir.name:
            info.append(f"name「{name}」和目錄名「{skill_dir.name}」不一致")
    if fm is not None and not desc:
        err.append("frontmatter 缺 description")
    elif desc:
        stats["desc_chars"] = len(desc)
        low = desc.lower()
        if len(desc) > 1024:
            err.append(f"description {len(desc)} 字元，超過 1024 上限")
        if len(desc) < 30:
            warn.append(f"description 只有 {len(desc)} 字元，說不清做什麼和何時用")
        if not any(c in low for c in WHEN_CUES):
            warn.append("description 沒寫何時用（觸發場景或觸發詞），agent 難以判斷該不該載入")
        elif len(desc) > 250 and not any(c in low[:250] for c in WHEN_CUES):
            info.append("觸發場景寫在 description 第 250 字元之後，部分 runtime 會截斷")
        if re.match(r"^(i |i'm |我可以|我能|我是|you can )", low):
            warn.append("description 用了第一或第二人稱，應寫成第三人稱")

    if body_lines > 500:
        warn.append(f"正文 {body_lines} 行，超過 500 行；分支用到的細節應下沉到 references/")

    refs = sorted(set(REF_PATH.findall(body)))
    for ref in refs:
        if not (skill_dir / ref).exists():
            warn.append(f"引用的檔案不存在：{ref}（若只是舉例的路徑可忽略）")
    for sub in ("references", "reference"):
        d = skill_dir / sub
        if d.is_dir():
            for f in sorted(d.iterdir()):
                if f.is_file() and f.name not in body and not f.name.startswith("."):
                    info.append(f"{sub}/{f.name} 沒有在 SKILL.md 裡被提到，agent 不會去讀它")

    lines = body.splitlines()
    for i, line in enumerate(lines):
        n = i + 1 + off
        if SECRET.search(line):
            err.append(f"第 {n} 行疑似寫了金鑰")
        if HOME_PATH.search(line):
            warn.append(f"第 {n} 行有個人目錄的絕對路徑，換臺機器就失效，也洩露使用者名稱")
        if RISKY.search(line):
            ctx = " ".join(lines[max(0, i - 1):i + 2])
            if not any(g in ctx for g in GUARD):
                warn.append(f"第 {n} 行有破壞性命令，上下一行內沒有確認或禁止說明")
        if RUNTIME_LOCK.search(line):
            info.append(f"第 {n} 行出現綁定單一 runtime 的措辭（講解或舉例時屬誤報，需讀上下文）")
        if UNFINISHED.search(line):
            info.append(f"第 {n} 行有未完成標記")
    for sub in ("references", "reference", "scripts"):  # 金鑰和個人路徑連同附帶檔案一起掃
        d = skill_dir / sub
        for f in sorted(d.rglob("*")) if d.is_dir() else []:
            if not f.is_file() or f.stat().st_size > 1_000_000 or "__pycache__" in f.parts:
                continue
            try:
                extra = f.read_text(encoding="utf-8")
            except (UnicodeDecodeError, OSError):
                continue
            rel = f.relative_to(skill_dir)
            if SECRET.search(extra):
                err.append(f"{rel} 裡疑似寫了金鑰")
            if HOME_PATH.search(extra):
                warn.append(f"{rel} 裡有個人目錄的絕對路徑")
    soft = sum(body.count(w) for w in SOFT_WORDS)
    if soft >= 3:
        info.append(f"軟化措辭 {soft} 處（可以考慮、視情況等），執行時等於沒說")

    tests = skill_dir / "test-prompts.json"
    if not tests.exists():
        info.append("沒有 test-prompts.json，實測維度無從評起")
    else:
        try:
            items = json.loads(tests.read_text(encoding="utf-8"))
            n_hold = sum(1 for t in items if isinstance(t, dict) and t.get("split") == "holdout")
            stats["tests"] = len(items)
            if n_hold == 0:
                info.append(f"測試集 {len(items)} 條，沒有留出集（split=holdout），無法查過擬合")
        except (ValueError, OSError):
            warn.append("test-prompts.json 不是合法 JSON")
    return err, warn, info, stats


def find_skills(paths):
    found = []
    for p in map(Path, paths):
        p = p.expanduser()
        if (p / "SKILL.md").is_file():
            found.append(p.resolve())
            continue
        for depth in (1, 2, 3):
            for f in p.glob("/".join(["*"] * depth) + "/SKILL.md"):
                parts = f.relative_to(p).parts[:-1]
                if any(x in SKIP_DIRS or x.startswith(".") for x in parts):
                    continue
                found.append(f.parent.resolve())
    return sorted(set(found))


def cmd_check(args):
    skills = find_skills(args.paths)
    if not skills:
        sys.exit("沒找到 SKILL.md。傳入一個 skill 目錄，或裝有多個 skill 的上級目錄。")
    rows = []
    for s in skills:
        err, warn, info, stats = check_skill(s)
        rows.append({"skill": s.name, "path": str(s), "errors": err, "warnings": warn, "info": info, **stats})
    rows.sort(key=lambda r: (-len(r["errors"]), -len(r["warnings"]), r["skill"]))
    if args.json:
        print(json.dumps(rows, ensure_ascii=False, indent=2))
        return
    print(f"體檢 {len(rows)} 個 skill（證據等級 E0：只讀檔案，沒有執行）\n")
    print(f"{'skill':<34}{'錯誤':>4}{'警告':>4}{'提示':>4}{'正文行':>7}{'描述字元':>8}")
    for r in rows:
        print(f"{r['skill'][:33]:<34}{len(r['errors']):>6}{len(r['warnings']):>6}{len(r['info']):>6}"
              f"{r['lines']:>9}{r.get('desc_chars', 0):>10}")
    detail = rows if len(rows) == 1 or args.verbose else [r for r in rows if r["errors"] or r["warnings"]][:args.top]
    for r in detail:
        print(f"\n■ {r['skill']}  {r['path']}")
        for tag, key in (("錯誤", "errors"), ("警告", "warnings"), ("提示", "info")):
            for msg in r[key]:
                print(f"  [{tag}] {msg}")
    if len(detail) < len(rows) and not args.verbose:
        print(f"\n只展開了前 {len(detail)} 個有錯誤或警告的；加 -v 看全部。")


TRACE = re.compile(r"SKILL\.md|(按|根據|依照|遵循).{0,6}skill|\bs\d+/|following the skill|per the skill", re.I)


VERSIONS = re.compile(r"\bs\d+/")  # 新舊版互比時雙方都讀過 SKILL.md，提到它看不出誰新誰舊


def scrub(root, secrets, trace=TRACE):
    """抹掉產出裡能看出來歷的路徑，返回仍然留有來歷字樣的行（交給主 agent 判斷，不自動改正文）。"""
    roots = set()
    for x in filter(None, secrets):
        roots.update({x, x.replace("/private/", "/", 1) if x.startswith("/private/") else x})
    # 只吃到組名和測試 id 為止，後面的檔名和正文原樣保留
    tail = r"(?:/(?:runs|in)/[\w-]+(?:/[\w.-]+(?=/|\b))?|/s\d+\b)?"
    pats = [re.compile(re.escape(x.rstrip("/")) + tail) for x in sorted(roots, key=len, reverse=True)]
    left = []
    for f in sorted(root.rglob("*")):
        if not f.is_file() or f.stat().st_size > 2_000_000:
            continue
        try:
            text = f.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            continue
        cleaned = text
        for pat in pats:
            cleaned = pat.sub("<目錄>", cleaned)
        # 相對路徑也會露底：in/s0、runs/s1-holdout 這類組名一眼能認出新舊版
        cleaned = re.sub(r"\b(in|runs)/(?:s\d+|x|bare)(?:-holdout)?(?![\w-])", r"\1/<組>", cleaned)
        if cleaned != text:
            f.write_text(cleaned, encoding="utf-8")
        for n, line in enumerate(cleaned.splitlines(), 1):
            if trace.search(line):
                left.append(f"{f.relative_to(root)}:{n}  {line.strip()[:80]}")
    return left


def make_pairs(a_root, b_root, out, key_path, judges, tests=None, redact=(), seed=None, trace=TRACE):
    """把兩組產出配成盲評材料。返回來歷字樣提醒。"""
    a_root, b_root, out, key_path = Path(a_root), Path(b_root), Path(out), Path(key_path)
    names = [{d.name for d in r.iterdir() if d.is_dir()} if r.is_dir() else set() for r in (a_root, b_root)]
    if tests:
        names = [n & set(tests) for n in names]
    every = sorted(names[0] | names[1])
    if not every:
        sys.exit("兩組裡都沒有測試目錄。每條測試的產出應放在 <組>/<測試id>/ 下。")
    lost = [f"{r.name}/{t}" for r in (a_root, b_root) for t in every
            if not (r / t / "answer.md").is_file() or not (r / t / "answer.md").read_text(encoding="utf-8", errors="replace").strip()]
    if lost:
        sys.exit(f"這幾條沒有 answer.md 或是空的：{'、'.join(lost)}。沒跑完就等它；斷了只重派這幾條，不要拿空產出去評；"
                 "重派過還是不行，就用 judge 的 --tests 只評其餘的，並寫進報告的「未驗證」。")
    if out.resolve() in [key_path.resolve(), *key_path.resolve().parents]:
        sys.exit("金鑰檔案不能放在評委看得到的 --out 目錄裡。")
    if key_path.exists() or (out.is_dir() and any(out.iterdir())):
        sys.exit(f"{out} 這一輪已經配過對，重配會讓已交的票對不上號。補票直接用原來的目錄；確實要重來就加 --redo 或換名字。")
    rng, key, left = random.Random(seed), {}, set()
    for j in range(1, judges + 1):
        jname = f"j{j}"
        key[jname] = {}
        for t in every:
            if j % 2 == 0:  # 偶數評委看到的順序和前一位相反，抵消先看到誰的偏好
                a_first = key[f"j{j - 1}"][t]["A"] == "b"
            else:
                a_first = rng.random() < 0.5
            key[jname][t] = {"A": "a" if a_first else "b", "B": "b" if a_first else "a"}
            for label, side in key[jname][t].items():
                src, dst = (a_root if side == "a" else b_root) / t, out / jname / t / label
                shutil.copytree(src, dst, ignore=shutil.ignore_patterns("transcript.md", "__pycache__"),
                                ignore_dangling_symlinks=True)
                for f in [dst, *dst.rglob("*")]:
                    f.chmod(f.stat().st_mode | 0o200)
                own = [str(src.resolve()), str(src)]
                left.update(f"{side} 組 {t}/{x}" for x in scrub(
                    dst, own + [str(Path(r).expanduser().resolve()) for r in redact] + [str(Path(r).expanduser()) for r in redact], trace))
                for f in [dst, *dst.rglob("*")]:  # 舊版產出更早生成，檔案時間會露底
                    os.utime(f, (0, 0))
    key_path.parent.mkdir(parents=True, exist_ok=True)
    key_path.write_text(json.dumps(key, indent=2), encoding="utf-8")
    if left:
        print("提醒：下面這些行可能讓評委認出來歷（只列出，沒有改動）。answer.md裡明說自己用了skill的，改掉盲評目錄裡的那句；其餘不用管：")
        for x in sorted(left)[:12]:
            print("  - " + x)
    return key


def load_plan(work):
    w = Path(work).expanduser().resolve()
    try:
        return w, json.loads((w / "plan.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        sys.exit(f"{w} 不是工作目錄（沒有可讀的 plan.json）。先執行 darwin.py new <skill目錄>。")


def snapshot(skill, dst):
    """複製 skill 當前內容；測試集不進快照，否則執行者會讀到檢查項。"""
    if dst.exists():
        shutil.rmtree(dst)
    shutil.copytree(skill, dst, ignore=shutil.ignore_patterns(".git", "__pycache__", *TEST_FILES),
                    ignore_dangling_symlinks=True)


def files_in(root):
    return {f.relative_to(root) for f in root.rglob("*")
            if f.is_file() and ".git" not in f.parts and "__pycache__" not in f.parts and f.name not in TEST_FILES}


def same_tree(a, b):
    fa = files_in(a)
    return fa == files_in(b) and all((a / f).read_bytes() == (b / f).read_bytes() for f in fa)


def fill(name, **kw):
    text = (HOME / "templates" / "prompts" / f"{name}.md").read_text(encoding="utf-8")
    for k, v in kw.items():
        text = text.replace("{{" + k + "}}", str(v))
    return text


def dispatch(paths, who, then=""):
    many = "，在同一條訊息裡一次派出、併發執行。每個只給下面對應的一句話：" if len(paths) > 1 else "，只給下面這一句話："
    print(f"\n下一步：派 {len(paths)} 個獨立的{who}{many}")
    for p in paths:
        print(f"  完整閱讀 {p} ，照裡面寫的做。")
    if then:
        print(f"交齊後執行：{then}\n等完成通知；沒有通知的環境直接執行上面這條，缺哪份它會指出來。不要自己寫循環去查檔案。")


def pick(plan, split, ids=None):
    want = set(ids.split(",")) if ids else None
    return [t for t in plan["tests"] if t["split"] == split and (want is None or t["id"] in want)]


def cmd_new(args):
    skill = Path(args.skill).expanduser().resolve()
    if not (skill / "SKILL.md").is_file():
        sys.exit(f"{skill} 裡沒有 SKILL.md。")
    tf = Path(args.tests).expanduser().resolve() if args.tests else skill / "test-prompts.json"
    try:
        tests = json.loads(tf.read_text(encoding="utf-8"))
        assert isinstance(tests, list) and tests
    except OSError:
        sys.exit(f"沒有測試集 {tf}。先按 SKILL.md「第1步」寫好，給使用者確認後再來。")
    except (ValueError, AssertionError):
        sys.exit(f"{tf} 不是合法的 JSON 陣列。")
    bad, seen = [], set()
    for i, t in enumerate(tests):
        tid = str(t.get("id", "")) if isinstance(t, dict) else ""
        if not re.fullmatch(r"\w[\w.-]*", tid) or tid in seen:
            bad.append(f"第 {i + 1} 條的 id「{tid}」為空、重複或含特殊字元")
            continue
        seen.add(tid)
        t["id"] = tid  # 老測試集常用整數 id
        for k in ("files", "checks"):
            v = t.get(k) or []
            t[k] = [v] if isinstance(v, str) else v
            if not isinstance(t[k], list) or not all(isinstance(x, str) for x in t[k]):
                bad.append(f"{tid} 的 {k} 應為字串陣列")
                t[k] = []
        if not str(t.get("prompt", "")).strip():
            bad.append(f"{tid} 沒有 prompt")
        t["split"] = t.get("split") or "dev"
        if t["split"] not in ("dev", "holdout"):
            bad.append(f"{tid} 的 split 只能是 dev 或 holdout")
        t["files"] = [str((tf.parent / f).resolve()) for f in t["files"]]
        bad += [f"{tid} 的輸入檔案不存在：{f}" for f in t["files"] if not Path(f).exists()]
    if bad:
        sys.exit("測試集有問題，改好再來：\n  - " + "\n  - ".join(bad))
    if args.work:
        work = Path(args.work).expanduser().resolve()
    else:  # 預設放當前專案裡：子 agent 對專案目錄通常有寫權限，不會逐個彈確認
        cwd = Path.cwd().resolve()
        work = cwd / ".darwin-work" / f"{skill.name}-{datetime.now():%m%d-%H%M%S}"
        if "skills" in cwd.parts or cwd == skill or skill in cwd.parents or not os.access(cwd, os.W_OK):
            work = Path(tempfile.mkdtemp(prefix="darwin-")).resolve()
    if "skills" in work.parts:
        sys.exit("工作目錄不要放在 skills 目錄下面：裡面的 SKILL.md 副本會被當成新 skill 掃出來。")
    if (work / "plan.json").exists():
        sys.exit(f"{work} 已經是一個工作目錄。接著用它，或換一個 --work。")
    work.mkdir(parents=True, exist_ok=True)
    (work / ".gitignore").write_text("*\n", encoding="utf-8")
    snapshot(skill, work / "s0")
    plan = {"skill": str(skill), "name": skill.name, "tests": tests}
    (work / "plan.json").write_text(json.dumps(plan, ensure_ascii=False, indent=2), encoding="utf-8")
    d, h = len(pick(plan, "dev")), len(pick(plan, "holdout"))
    print(f"工作目錄 W：{work}")
    print(f"原始版快照：{work / 's0'}（已去掉測試集；不在 git 裡時，回滾就用它）")
    print(f"測試集：開發集 {d} 條，留出集 {h} 條")
    print(f"下一步：darwin.py run {work} x s0")
    print(f"預計子 agent：只評估 {2 * d + 2} 個；優化跑一輪共 {3 * d + 2 * h + 6} 個（分 6 批併發），每多一輪加 {d + 2} 個")
    if d < 2:
        print("提醒：開發集不足 2 條，一條測試的勝負說明不了什麼。")
    if h == 0:
        print("提醒：沒有留出集，查不出改動是不是在迎合測試，報告裡要寫明。")
    if d > 3 or h > 3:
        print("提醒：每多 1 條開發集，每一輪都多 1 個執行者。先用 2 到 3 條跑通，剩下的留著複測。")


def cmd_run(args):
    w, plan = load_plan(args.work)
    tests = pick(plan, args.split, args.tests)
    if not tests:
        sys.exit(f"測試集裡沒有 split={args.split} 的條目。")
    prompts = []
    for g in args.groups:
        if g != "x" and not re.fullmatch(r"s\d+", g):
            sys.exit(f"組名「{g}」不對：x 是裸跑，s0 是原始版，s1、s2……是第幾輪的新版。")
        if g != "x" and g != "s0" and (args.refresh or not (w / g).exists()):
            snapshot(Path(plan["skill"]), w / g)
            print(f"已給 {plan['skill']} 當前內容拍快照：{w / g}")
        elif g not in ("x", "s0") and args.split == "dev" and not same_tree(Path(plan["skill"]), w / g):
            print(f"注意：用的是 {g} 原來的快照，和 skill 當前內容不一樣。要測當前內容就加 --refresh。")
        slot = g + ("-holdout" if args.split == "holdout" else "")
        for t in tests:
            out, inp = w / "runs" / slot / t["id"], w / "in" / slot / t["id"]
            for d in (out, inp):
                if d.exists():
                    if not args.redo and any(d.iterdir()) and d == out:
                        sys.exit(f"{out} 裡已經有產出。要重跑就加 --redo（只重跑某幾條再加 --tests）。")
                    shutil.rmtree(d)
            out.mkdir(parents=True)
            files, names = [], [Path(f).name for f in t["files"]]
            for i, f in enumerate(map(Path, t["files"]), 1):
                dst = (inp / str(i) if names.count(f.name) > 1 else inp) / f.name  # 同名檔案分開放
                dst.parent.mkdir(parents=True, exist_ok=True)
                (shutil.copytree if f.is_dir() else shutil.copy2)(f, dst)
                files.append(str(dst))
            readable = (["skill目錄"] if g != "x" else []) + (["輸入檔案"] if files else []) + ["你的產出目錄"]
            pf = w / "prompts" / f"{slot}-{t['id']}.md"
            pf.parent.mkdir(exist_ok=True)
            pf.write_text(fill(
                "run", PROMPT=t["prompt"], OUT=out, READABLE="、".join(readable),
                SKILL_LINE=f"\n開始前先完整閱讀 {w / g}/SKILL.md，並按它的指引做；它提到的附帶檔案在同一目錄下，需要時再讀。\n"
                if g != "x" else "\n不要載入任何skill。\n",
                FILES_LINE=("輸入檔案：" + "、".join(files) + "\n") if files else ""), encoding="utf-8")
            prompts.append(pf)
    gs, tail = args.groups, " --split holdout" if args.split == "holdout" else ""
    then = f"darwin.py judge {w} {gs[0] if len(gs) == 2 else '<上一保留版>'} {gs[-1]}{tail}"
    dispatch(prompts, "執行者（子 agent）", then + (f"，再執行 darwin.py review {w}" if gs == ["x", "s0"] else ""))


def cmd_restore(args):
    w, plan = load_plan(args.work)
    skill, snap = Path(plan["skill"]), w / args.group
    if not (snap / "SKILL.md").is_file():
        sys.exit(f"沒有 {args.group} 這一版快照。")
    keep = w / "replaced" / f"{datetime.now():%H%M%S-%f}"  # 被換下的檔案都留一份，不直接覆蓋

    def stash(r):
        (keep / r).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(skill / r, keep / r)

    want, back, gone, failed = {f for f in files_in(snap) if f.name != "results.tsv"}, [], [], []  # 執行記錄不回滾
    later = set().union(*(files_in(d) for d in w.glob("s[0-9]*") if d.is_dir())) - want
    later = {f for f in later if f.name != "results.tsv"}
    for r in sorted(want | later):
        dst = skill / r
        try:
            if r in later:
                if dst.is_file():
                    stash(r)
                    dst.unlink()
                    gone.append(str(r))
            elif not dst.is_file() or dst.read_bytes() != (snap / r).read_bytes():
                if dst.is_file():
                    stash(r)
                    dst.chmod(dst.stat().st_mode | 0o200)
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(snap / r, dst)
                back.append(str(r))
        except OSError as e:
            failed.append(f"{r}（{e.strerror}）")
    if not (back or gone or failed):
        print(f"{skill} 本來就和 {args.group} 一致，沒有改動。")
        return
    print(f"{skill} 已恢復成 {args.group}。恢復：{'、'.join(back) or '無'}")
    if gone:
        print(f"移走了這一版沒有的檔案：{'、'.join(gone)}。其中如果有使用者自己建的，請移回去。")
    if keep.exists():
        print(f"被換下的內容都在 {keep}")
    if failed:
        sys.exit("這些檔案沒恢復成功，請手工處理：" + "、".join(failed))


def cmd_review(args):
    w, plan = load_plan(args.work)
    snap = w / args.group
    err, warn, info, _ = check_skill(snap)
    lines = [f"- [{k}] {m}" for k, ms in (("錯誤", err), ("警告", warn), ("提示", info)) for m in ms
             if "test-prompts.json" not in m and "和目錄名" not in m]
    trs = sorted((w / "runs" / args.group).glob("*/transcript.md"))
    pf = w / "prompts" / f"review-{args.group}.md"
    pf.parent.mkdir(exist_ok=True)
    pf.write_text(fill("review", SKILL=snap, RUBRIC=HOME / "references" / "rubric.md",
                       CHECK="\n".join(lines) or "- 沒有發現問題", OUT=w / f"e1-{args.group}.md",
                       TRANSCRIPTS="\n".join(f"- {t}" for t in trs) or "- （還沒有執行記錄，只做讀評）"), encoding="utf-8")
    dispatch([pf], "讀評者（子 agent）")
    print(f"讀評結果會寫在 {w / f'e1-{args.group}.md'}")


def cmd_judge(args):
    w, plan = load_plan(args.work)
    a, b = args.groups
    suf = "-holdout" if args.split == "holdout" else ""
    ra, rb, name = w / "runs" / (a + suf), w / "runs" / (b + suf), f"{a}-{b}{suf}"
    tests = pick(plan, args.split, args.tests)
    if not tests:
        sys.exit("沒有符合條件的測試。")
    n = args.judges or (1 if a == "x" else 2)
    if args.redo:
        shutil.rmtree(w / "blind" / name, ignore_errors=True)
        (w / "keys" / f"{name}.json").unlink(missing_ok=True)
    make_pairs(ra, rb, w / "blind" / name, w / "keys" / f"{name}.json", n, [t["id"] for t in tests], [w],
               trace=TRACE if a == "x" else VERSIONS)
    ref = w / "blind" / f"{name}-skill自帶檔案"
    shutil.rmtree(ref, ignore_errors=True)
    for g in (a, b):  # 兩版的附帶檔案都放進來，看不出哪份產出來自新版；不給 SKILL.md：評的是產出，不是文件
        if g != "x":
            shutil.copytree(w / g, ref, ignore=shutil.ignore_patterns("SKILL.md", "README*", "tests", "results.tsv"),
                            dirs_exist_ok=True)
    has_ref = ref.is_dir() and any(f.is_file() for f in ref.rglob("*"))
    vdir = w / "votes" / name
    if vdir.exists():
        shutil.rmtree(vdir)
    vdir.mkdir(parents=True)
    tl = "\n\n".join(f"測試 {t['id']}\n任務：{t['prompt']}\n檢查項（共{len(t['checks'])}條）：" +
                     ("".join(f"\n  {i}. {c}" for i, c in enumerate(t["checks"], 1)) or "無") for t in tests)
    prompts = []
    for j in range(1, n + 1):
        d, verify = w / "blind" / name / f"j{j}", has_ref and j == n
        pf = w / "prompts" / f"judge-{name}-j{j}.md"
        pf.write_text(fill(
            "judge", DIR=d, TESTS=tl, VOTE=vdir / f"j{j}.json", READABLE=f"{d}、{ref}" if verify else d,
            VERIFY=f"4. 產出裡用到的腳本、參數、檔案是否真實存在，到 {ref} 核對；在那裡找得到就不算虛構。\n" if verify else ""), encoding="utf-8")
        prompts.append(pf)
    dispatch(prompts, "評委（子 agent）", f"darwin.py tally {w} {a} {b}{' --split holdout' if suf else ''} --log \"<一句話說明>\"")


def cmd_pair(args):
    if args.redo:
        shutil.rmtree(args.out, ignore_errors=True)
        Path(args.key).unlink(missing_ok=True)
    key = make_pairs(args.a, args.b, args.out, args.key, args.judges,
                     args.tests.split(",") if args.tests else None, args.redact, args.seed)
    print(f"已生成 {args.judges} 位評委的盲評材料，各讀各的：{'、'.join(str(Path(args.out) / j) for j in key)}")
    print(f"金鑰在 {args.key}（a=舊版或裸跑，b=新版或帶 skill）。計票前不要開啟，也不要給評委。")


def read_ballots(key, votes, totals):
    """校驗選票；有問題就列清楚並退出，不出半截裁決。"""
    ballots, absent, problems = {}, [], []
    for jname in key:
        try:
            ballots[jname] = json.loads((Path(votes) / f"{jname}.json").read_text(encoding="utf-8"))
            if not isinstance(ballots[jname], list):
                raise ValueError
        except (OSError, ValueError):
            absent.append(jname)
    if absent:
        sys.exit(f"這些評委的投票檔案缺失或沒寫完整：{', '.join(absent)}（目錄 {votes}）。"
                 "只重派這幾位，用各自原來的 prompt，已交的票不用重來。")
    per_test, facts, slight, decided = {}, [], 0, 0
    for jname, mapping in key.items():
        votes_ = [v for v in ballots[jname] if isinstance(v, dict)]
        seen = [v.get("test") for v in votes_]
        problems += [f"{jname} 對 {t} 的投票有 {seen.count(t)} 條，應為 1 條" for t in mapping if seen.count(t) != 1]
        problems += [f"{jname} 投了不存在的測試 id：{t}" for t in seen if t not in mapping]
        for v in votes_:
            t = v.get("test")
            if t not in mapping:
                continue
            rec = per_test.setdefault(t, {"b": 0, "a": 0, "tie": 0, "clear": set(), "chk_a": [], "chk_b": []})
            prefer = str(v.get("prefer", "")).strip().upper()
            if prefer not in ("A", "B", "TIE"):
                problems.append(f"{jname} / {t} 的 prefer 是「{v.get('prefer')}」，只能是 A、B 或 tie")
                continue
            rec[mapping[t].get(prefer, "tie")] += 1
            if prefer != "TIE":
                margin = str(v.get("margin", "")).strip().lower()
                if margin not in ("clear", "slight"):
                    problems.append(f"{jname} / {t} 的 margin 是「{v.get('margin')}」，只能是 clear 或 slight")
                    continue
                decided, slight = decided + 1, slight + (margin == "slight")
                if margin == "clear":
                    rec["clear"].add(mapping[t][prefer])
            top = totals.get(t)
            raw = [v.get("A_checks_passed"), v.get("B_checks_passed")]
            if top == 0 or (top is None and not any(raw)):
                raw = []
            for label, n in zip("AB", raw):
                try:
                    n = float(n)
                    if n < 0 or (top is not None and n > top):
                        raise ValueError
                    rec["chk_" + mapping[t][label]].append(n)
                except (TypeError, ValueError):
                    problems.append(f"{jname} / {t} 的 {label}_checks_passed 是「{n}」，應為 0 到 {'檢查項總數' if top is None else top} 的數字")
            if str(v.get("fact_claim") or "").strip():
                facts.append(f"{jname} / {t}：{v['fact_claim']}")
    if problems or not per_test:
        print("投票檔案有問題，不出裁決。讓對應評委補齊或重寫後再計票：")
        for x in problems or ["沒有任何有效投票"]:
            print("  - " + x)
        sys.exit(2)
    return per_test, facts, slight, decided


def cmd_tally(args):
    plan, old, new, totals, kind = None, args.old_skill, args.new_skill, {}, "e2-dev"
    if args.work:
        w, plan = load_plan(args.work)
        if len(args.groups) != 2:
            sys.exit("要寫明比的是哪兩組，如 tally <W> x s0，或 tally <W> s0 s1。")
        a, b = args.groups
        hold = args.split == "holdout"
        name = f"{a}-{b}" + ("-holdout" if hold else "")
        key_file, votes = w / "keys" / f"{name}.json", w / "votes" / name
        totals = {t["id"]: len(t["checks"]) for t in plan["tests"]}
        kind = "e2-holdout" if hold else "e2-dev"
        if a != "x" and not hold:
            old, new = w / a / "SKILL.md", w / b / "SKILL.md"
        if not key_file.is_file():
            sys.exit(f"還沒有 {name} 這一輪的盲評材料，先執行 judge。")
    elif args.key and args.votes:
        key_file, votes = Path(args.key), args.votes
    else:
        sys.exit("用法：tally <W> <組a> <組b> [--split holdout]，或 tally --key <金鑰> --votes <票目錄>。")
    key = json.loads(Path(key_file).read_text(encoding="utf-8"))
    per_test, facts, slight, decided = read_ballots(key, votes, totals)

    win = lose = tie = 0
    regress = []
    cast = sum(r["a"] + r["b"] + r["tie"] for r in per_test.values())
    # 「略好」多半是單次執行的波動，不單獨算勝負；但每條測試的每一票都倒向同一邊，就不像波動了
    sweep = len(per_test) > 1 and cast in (sum(r["a"] for r in per_test.values()), sum(r["b"] for r in per_test.values()))
    print("逐條結果（b=新版或帶 skill，a=舊版或裸跑；過半評委選同一邊、且不全是「略好」，才算勝負）")
    if sweep:
        print("所有票都投了同一邊，這時「略好」也算數。")
    for t, r in sorted(per_test.items()):
        n = r["a"] + r["b"] + r["tie"]
        side = "b" if r["b"] * 2 > n else "a" if r["a"] * 2 > n else ""
        res = {"b": "勝", "a": "負"}[side] if side and (sweep or side in r["clear"]) else "平"
        win, lose, tie = win + (res == "勝"), lose + (res == "負"), tie + (res == "平")
        chk = ""
        if r["chk_a"] and r["chk_b"]:
            ma, mb = statistics.median(r["chk_a"]), statistics.median(r["chk_b"])
            chk = f"  檢查項 a={ma:g} b={mb:g}" + (f" / {totals[t]}" if t in totals else "")
            if mb < ma:
                regress.append(t)
        print(f"  {t}: {res}（票 b{r['b']} / a{r['a']} / 平{r['tie']}）{chk}")
    score = f"{win}勝{tie}平{lose}負"
    print(f"\n合計：{score}")
    has_chk = [r for r in per_test.values() if r["chk_a"]]
    sa, sb = (sum(statistics.median(r[k]) for r in has_chk) for k in ("chk_a", "chk_b"))
    top = sum(totals.get(t, 0) for t in per_test)
    if has_chk:
        print(f"檢查項通過：a={sa:g} b={sb:g}" + (f"，共 {top} 條" if top else ""))
    if slight:
        print(f"選了邊的 {decided} 票裡有 {slight} 票只是略好")

    helped = win > lose or (win == lose and has_chk and sb > sa)
    gain = "有用" if helped else "幫倒忙" if lose > win else "有好有壞" if win else "沒差別"
    verdict = why = then = ""
    if old and new:
        o, n = Path(old).stat().st_size, Path(new).stat().st_size
        bo, bn = body(old), body(new)
        print(f"SKILL.md 體積：{o} → {n} 位元組（{(n - o) / o:+.0%}），其中正文 {len(bo)} → {len(bn)}")
        rest = [{f: (d / f).read_bytes() for f in files_in(d) if f.name != "SKILL.md"} for d in (Path(old).parent, Path(new).parent)] if plan else [0, 1]
        if bo == bn and rest[0] == rest[1]:
            verdict, why = "pending", "只動了 description，盲評看不出好壞，按觸發測試裁決"
        elif regress:
            verdict, why = "revert", f"檢查項倒退：{', '.join(regress)}"
        elif win > lose:
            verdict, why = "keep", "更好"
        elif lose > win:
            verdict, why = "revert", "更差"
        elif has_chk and sb > sa:
            verdict, why = "keep", f"勝負打平，檢查項多過 {sb - sa:g} 條"
        elif len(bn) < len(bo):
            verdict, why = "keep", "效果打平且正文更短"
        else:
            verdict, why = "revert", "效果打平，正文又沒有變短，沒有證據的改動不保留；其中能用命令證明的硬傷修復，恢復後可以單獨補回"
        print(f"裁決：{verdict}（{why}）")
        if plan and verdict == "keep":
            then = "提交這一版。還有沒過的檢查項就再改一輪，否則驗收：" + (
                f"darwin.py run {w} s0 {b} --split holdout" if pick(plan, "holdout") else "沒有留出集，直接給使用者看 diff 和裁決")
        elif plan and verdict == "revert":
            then = f"darwin.py restore {w} {a}。還有一輪就只留依據最硬的幾處再試；不再改就" + ("直接寫報告" if a == "s0" else f"拿 {a} 去驗收")
    elif kind == "e2-holdout" and args.groups and args.groups[0] != "x":
        bad = lose > win or bool(regress)
        verdict, why = ("reject", f"留出集{'檢查項倒退：' + '、'.join(regress) if regress else '變差'}") if bad else ("accept", "留出集沒有變差")
        print(f"驗收：{'不通過' if bad else '通過'}（{why}）")
        then = "先看輸掉或倒退的那條差在哪，是不是改動造成的，再給使用者看" if bad else "給使用者看 diff、每輪裁決和留出集結果，由他決定留不留"
    else:
        print(f"增益：{gain}")
        if top and has_chk:
            cap = 3 if lose > win else 10 if helped else 6
            d8 = min(cap, round(sb / top * 10))
        else:
            d8 = 2 if lose > win else 5 if win <= lose else 8 if tie or lose else 10
        print(f"維度8（實測表現）：{d8} 分")
        if args.work and args.groups[0] == "x":
            total = read_total(w / f"e1-{args.groups[1]}.md", d8)
            print(f"讀評總分：{total:g}/100（只用於找毛病）" if total else "讀評總分：讀評者還沒交，或第一行沒按格式寫分數")
            then = f"只要評估就寫報告；要優化就改 skill，改完 darwin.py run {w} s1" if gain in ("有用", "有好有壞") else "停下來問使用者（SKILL.md 第2步的表）"
    if facts:
        print("\n⚠ 有評委提出可核實的事實性指控。先去驗證，成立則以事實為準，不看票數：")
        for f in facts:
            print("  - " + f)
    if args.log is not None:
        name = plan["name"] if plan else Path(new or ".").resolve().parent.name
        note = (f"{'→'.join(args.groups)}：" if args.groups else "") + args.log + (f"；檢查項{sa:g}→{sb:g}" + (f"/{top}" if top else "") if has_chk else "") + (f"；{why}" if why else "")
        write_log(name, plan["skill"] if plan else None, score, verdict or "baseline", note, kind,
                  Path(args.work).expanduser() if args.work else None)
    if then:
        print(f"\n下一步：{then}")


def body(path):
    """SKILL.md 去掉 frontmatter 的正文；補觸發詞會讓 description 變長，不該算成正文變長。"""
    text = Path(path).read_bytes().replace(b"\r\n", b"\n")
    return re.sub(rb"\A---\n.*?\n---\n", b"", text, count=1, flags=re.S).strip()


WEIGHTS = {1: 7, 2: 12, 3: 12, 4: 6, 5: 18, 6: 4, 7: 12, 8: 23, 9: 6}


def read_total(path, d8):
    try:
        line = next(x for x in path.read_text(encoding="utf-8").splitlines() if x.strip())
    except (OSError, StopIteration):
        return None
    got = {int(k): float(v) for k, v in re.findall(r"\b([1-9])\s*[=：:]\s*(\d+(?:\.\d+)?)", line)}
    got[8] = d8
    if set(got) != set(WEIGHTS) or not all(0 <= v <= 10 for v in got.values()):
        return None
    return round(sum(WEIGHTS[k] * v for k, v in got.items()) / 10, 1)


def write_log(name, skill, score, status, note, kind, work):
    commit = "-"
    if skill:
        try:
            r = subprocess.run(["git", "-C", skill, "rev-parse", "--short", "HEAD"], capture_output=True, text=True, timeout=10)
            commit = r.stdout.strip() if r.returncode == 0 and r.stdout.strip() else "-"
        except (OSError, subprocess.SubprocessError):
            pass
    row = "\t".join(re.sub(r"[\t\r\n]+", " ", str(x)) for x in (
        datetime.now().strftime("%Y-%m-%dT%H:%M"), commit, name, "-", score, status, "-", note, kind)) + "\n"
    head = "timestamp\tcommit\tskill\told_score\tnew_score\tstatus\tdimension\tnote\teval_mode\n"
    for path in filter(None, (HOME / "results.tsv", work and work / "results.tsv")):
        try:
            fresh = not path.exists() or path.stat().st_size == 0
            with open(path, "a", encoding="utf-8") as f:
                f.write((head if fresh else "") + row)
            print(f"已記入 {path}")
            return
        except OSError:
            continue
    print("results.tsv 寫不進去，把這一行交給使用者儲存：\n" + row)


def main():
    for stream in (sys.stdout, sys.stderr):  # Windows 控制檯預設編碼打不出中文
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    split = dict(choices=("dev", "holdout"), default="dev", help="開發集或留出集，預設 dev")

    c = sub.add_parser("check", help="零 token 體檢")
    c.add_argument("paths", nargs="+", help="skill 目錄，或裝有多個 skill 的目錄")
    c.add_argument("--json", action="store_true")
    c.add_argument("-v", "--verbose", action="store_true", help="展開所有 skill 的明細")
    c.add_argument("--top", type=int, default=10)
    c.set_defaults(fn=cmd_check)

    c = sub.add_parser("new", help="建工作目錄、拍原始版快照、核對測試集")
    c.add_argument("skill", help="要評估或優化的 skill 目錄")
    c.add_argument("--tests", help="測試集路徑，預設 <skill>/test-prompts.json")
    c.add_argument("--work", help="工作目錄；預設建在當前目錄的 .darwin-work/ 下，當前目錄在 skills 裡或不可寫時改用系統臨時目錄")
    c.set_defaults(fn=cmd_new)

    c = sub.add_parser("run", help="備好執行者的 prompt、輸入和產出目錄")
    c.add_argument("work")
    c.add_argument("groups", nargs="+", help="x=裸跑，s0=原始版，s1、s2……=第幾輪的新版（自動給 skill 當前內容拍快照）")
    c.add_argument("--split", **split)
    c.add_argument("--tests", help="只備這些測試 id，逗號分隔")
    c.add_argument("--redo", action="store_true", help="清掉這幾條已有的產出重跑")
    c.add_argument("--refresh", action="store_true", help="重新拍這一組的快照（skill 又改過時用）")
    c.set_defaults(fn=cmd_run)

    c = sub.add_parser("restore", help="把目標 skill 恢復成某一版快照")
    c.add_argument("work")
    c.add_argument("group", help="s0=原始版，s1……=第幾輪的版本")
    c.set_defaults(fn=cmd_restore)

    c = sub.add_parser("review", help="備好 9 維讀評的 prompt")
    c.add_argument("work")
    c.add_argument("group", nargs="?", default="s0")
    c.set_defaults(fn=cmd_review)

    c = sub.add_parser("judge", help="備好盲評材料和評委 prompt")
    c.add_argument("work")
    c.add_argument("groups", nargs=2, metavar=("a", "b"), help="a=舊版或 x，b=新版")
    c.add_argument("--split", **split)
    c.add_argument("--tests", help="只評這些測試 id，逗號分隔（有一條怎麼也跑不完時用）")
    c.add_argument("--judges", type=int, help="預設：對裸跑 1 位，新舊版 2 位")
    c.add_argument("--redo", action="store_true", help="作廢這一輪已有的盲評材料和選票，重新配對")
    c.set_defaults(fn=cmd_judge)

    c = sub.add_parser("tally", help="計票並給出裁決")
    c.add_argument("work", nargs="?")
    c.add_argument("groups", nargs="*", help="和 judge 用同樣的兩組")
    c.add_argument("--split", **split)
    c.add_argument("--log", metavar="說明", help="把這次結果記進 results.tsv，說明寫這一輪的假設")
    c.add_argument("--key", help="不用工作目錄時：金鑰檔案")
    c.add_argument("--votes", help="不用工作目錄時：票目錄，內含 j1.json、j2.json……")
    c.add_argument("--old-skill", help="不用工作目錄時：舊版 SKILL.md")
    c.add_argument("--new-skill", help="不用工作目錄時：新版 SKILL.md")
    c.set_defaults(fn=cmd_tally)

    c = sub.add_parser("pair", help="只做盲評配對（judge 的底層）")
    c.add_argument("--a", required=True, help="舊版或裸跑的產出目錄，下面每條測試一個子目錄")
    c.add_argument("--b", required=True, help="新版或帶 skill 的產出目錄")
    c.add_argument("--out", required=True, help="盲評材料輸出目錄（給評委看）")
    c.add_argument("--key", required=True, help="金鑰檔案路徑（不能在 --out 裡面）")
    c.add_argument("--judges", type=int, default=2)
    c.add_argument("--tests", help="只取這些測試 id，逗號分隔")
    c.add_argument("--redact", action="append", default=[], help="額外要從產出裡抹掉的路徑；可重複")
    c.add_argument("--seed", type=int, default=None)
    c.add_argument("--redo", action="store_true", help="作廢已有配對重來")
    c.set_defaults(fn=cmd_pair)

    args = ap.parse_args()
    args.fn(args)


if __name__ == "__main__":
    main()
