import csv
import os
import re
import sys
import unicodedata
from pathlib import Path
from dotenv import load_dotenv
from openai import OpenAI

BASE = Path(__file__).resolve().parent

# 从脚本所在目录加载 .env（不受当前工作目录影响）
load_dotenv(BASE / ".env")

client = OpenAI(
    api_key=os.environ["DEEPSEEK_API_KEY"],
    base_url="https://api.deepseek.com",
)

SYSTEM = (
    "德汉词典。德语译中文，中文译德语。纯文本输出，不用任何Markdown符号。"
    "单词：一行释义，名词加冠词和复数，动词加过去式和过去分词，其他词性不加任何额外信息，最后附一个短例句及中文。"
    "句子：只输出译文。"
)

# ---------- Anki 导出 ----------
ANKI_FILE = BASE / "anki" / "deepdict.txt"
ANKI_HEADER = (
    "#separator:tab\n"
    "#html:true\n"
    "#notetype:Basic\n"
    "#deck:Deutsch::Deepdict\n"
    "#tags column:3\n"
)
ANKI_NOTE = "如果已经导入 Anki，旧卡片需要在 Anki 里手动删除。"

HISTORY_FILE = BASE / ".deepdict_history"
LIST_DEFAULT = 20


def is_sentence(text):
    """粗略判断：有句末/句中标点、德语超过 3 个词、或中文超过 8 个字，就当作句子。"""
    if re.search(r"[.!?,;:。！？，；：]", text):
        return True
    if len(text.split()) > 3:
        return True
    if len(re.findall(r"[一-鿿]", text)) > 8:
        return True
    return False


def normalize_front(text):
    return " ".join(text.split())


def to_back(text):
    """多行文本 → Anki 的 Back 字段：去掉空行，换行变 <br>，tab 变空格。"""
    back = "<br>".join(line.strip() for line in text.splitlines() if line.strip())
    return back.replace("\t", " ")


def back_of(row):
    return row[1] if len(row) > 1 else ""


def read_anki():
    """读取 Anki 文件，返回 (文件头, 词条列表)。每个词条是一行的字段 [Front, Back, Tags, ...]。"""
    if not ANKI_FILE.exists():
        return ANKI_HEADER, []
    with ANKI_FILE.open(encoding="utf-8", newline="") as f:
        lines = f.readlines()
    n = 0
    while n < len(lines) and lines[n].startswith("#"):
        n += 1
    header = "".join(lines[:n]) or ANKI_HEADER
    rows = [row for row in csv.reader(lines[n:], delimiter="\t") if row]
    return header, rows


def write_anki(header, rows):
    """重写整个文件：先写临时文件再替换，中途出错也不会损坏原文件。"""
    ANKI_FILE.parent.mkdir(exist_ok=True)
    tmp = ANKI_FILE.with_name(ANKI_FILE.name + ".tmp")
    with tmp.open("w", encoding="utf-8", newline="") as f:
        f.write(header)
        csv.writer(f, delimiter="\t", lineterminator="\n").writerows(rows)
    os.replace(tmp, ANKI_FILE)


def save_to_anki(query, result):
    """把单词查询追加到 Anki 文件；句子和重复项跳过。
    返回这个词在单词本里的词头；句子或空结果返回 None。"""
    query = normalize_front(query)
    back = to_back(result)
    if not back or is_sentence(query):
        return None
    _, rows = read_anki()
    if any(row[0] == query for row in rows):
        return query
    ANKI_FILE.parent.mkdir(exist_ok=True)
    new_file = not ANKI_FILE.exists()
    with ANKI_FILE.open("a", encoding="utf-8", newline="") as f:
        if new_file:
            f.write(ANKI_HEADER)
        csv.writer(f, delimiter="\t", lineterminator="\n").writerow(
            [query, back, "deepdict"]
        )
    return query


# ---------- 翻译 ----------
def translate(text):
    r = client.chat.completions.create(
        model="deepseek-flash",
        messages=[{"role": "system", "content": SYSTEM},
                  {"role": "user", "content": text}],
        temperature=0.3,
    )
    return r.choices[0].message.content


def lookup(text):
    """查询并保存，返回这个词在单词本里的词头（没保存则为 None）。"""
    # 去掉 BOM（PowerShell 管道或某些复制来源会带上），避免空查询被发出和保存
    text = text.replace("﻿", "").strip()
    if not text:
        return None
    result = translate(text)
    print(result)
    try:
        return save_to_anki(text, result)
    except OSError as e:
        print(f"(Anki 保存失败: {e})", file=sys.stderr)
        return None


# ---------- 交互模式的 / 命令 ----------
# 命令名 → (用法, 说明)
COMMANDS = {
    "list": ("/list [数量|all]", "列出最新的词条，默认 20 条，如 /list5"),
    "find": ("/find 关键词", "在词头和释义里搜索"),
    "del": ("/del [词]", "删除词条"),
    "edit": ("/edit [词]", "修改词头和释义"),
    "redo": ("/redo [词]", "重新查询，确认后替换释义"),
    "undo": ("/undo", "撤销上一次删除或修改"),
    "help": ("/help", "显示本帮助"),
    "exit": ("/exit", "退出"),
}
WORD_COMMANDS = ("del", "edit", "redo")


def print_entry(row):
    print(row[0])
    for line in back_of(row).split("<br>"):
        print("    " + line)


def find_row(rows, word):
    """按词头找词条：先精确匹配，再忽略大小写。找不到或不唯一时打印提示并返回 None。"""
    word = normalize_front(word)
    for i, row in enumerate(rows):
        if row[0] == word:
            return i
    matches = [i for i, row in enumerate(rows) if row[0].casefold() == word.casefold()]
    if len(matches) == 1:
        return matches[0]
    if matches:
        names = "、".join(rows[i][0] for i in matches)
        print(f"有多个词条：{names}。请写准确的大小写。")
    else:
        print(f"单词本里没有「{word}」。")
    return None


class Session:
    """交互模式的状态：刚查过的词（/del 等不写词时用它）和撤销栈。"""

    def __init__(self, ask):
        # ask(message, default="", multiline=False) -> str；Ctrl+C 抛 KeyboardInterrupt
        self.ask = ask
        self.last = None
        self.undo_stack = []

    def lookup(self, text):
        self.last = lookup(text)

    def handle(self, line):
        """执行一条 / 命令。返回 False 表示退出。"""
        m = re.match(r"/([A-Za-z]+)\s*(.*)", line, re.S)
        name = m.group(1).lower() if m else ""
        arg = m.group(2).strip() if m else ""
        if name not in COMMANDS:
            # 不会混淆的前缀也算，如 /li5 → /list5
            matches = [c for c in COMMANDS if name and c.startswith(name)]
            if len(matches) != 1:
                hint = "、".join("/" + c for c in matches) if matches else "/help 查看可用命令"
                print(f"未知命令。试试 {hint}。")
                return True
            name = matches[0]
        if name == "exit":
            return False
        getattr(self, "cmd_" + name)(arg)
        return True

    def confirm(self, message):
        return self.ask(message).strip().lower() in ("y", "yes")

    def target(self, arg, name):
        """解析 /del、/edit、/redo 要操作的词条，返回 (文件头, 词条列表, 下标) 或 None。"""
        word = arg or self.last
        if not word:
            print(f"刚才没有查过要保存的单词。用法：/{name} 词")
            return None
        header, rows = read_anki()
        i = find_row(rows, word)
        return None if i is None else (header, rows, i)

    def cmd_help(self, arg):
        def cells(s):  # 终端里的显示宽度，中文占两格
            return sum(2 if unicodedata.east_asian_width(ch) in "WF" else 1 for ch in s)
        width = max(cells(usage) for usage, _ in COMMANDS.values())
        for usage, desc in COMMANDS.values():
            print(f"  {usage}{' ' * (width - cells(usage))}  {desc}")
        print("  /del、/edit、/redo 不写词时，作用于刚查过的词。其他输入都当作查询。")

    def cmd_list(self, arg):
        if not arg:
            n = LIST_DEFAULT
        elif arg.lower() == "all":
            n = None
        elif arg.isdigit() and int(arg) > 0:
            n = int(arg)
        else:
            print("用法：/list [数量|all]，如 /list5")
            return
        _, rows = read_anki()
        if not rows:
            print("单词本是空的。")
            return
        shown = rows[::-1][:n]
        for row in shown:
            print_entry(row)
        print(f"（共 {len(rows)} 条，显示了最新的 {len(shown)} 条）")

    def cmd_find(self, arg):
        if not arg:
            print("用法：/find 关键词")
            return
        key = arg.casefold()
        _, rows = read_anki()
        hits = [r for r in reversed(rows)
                if key in r[0].casefold() or key in back_of(r).casefold()]
        for row in hits:
            print_entry(row)
        print(f"（找到 {len(hits)} 条）")

    def cmd_del(self, arg):
        t = self.target(arg, "del")
        if not t:
            return
        header, rows, i = t
        row = rows[i]
        print_entry(row)
        if not self.confirm(f"删除「{row[0]}」？[y/N] "):
            print("已取消。")
            return
        del rows[i]
        write_anki(header, rows)
        self.undo_stack.append(("del", i, row))
        print(f"已删除「{row[0]}」。{ANKI_NOTE}")

    def cmd_edit(self, arg):
        t = self.target(arg, "edit")
        if not t:
            return
        header, rows, i = t
        old = rows[i]
        front = normalize_front(self.ask("词头：", default=old[0]))
        back = to_back(self.ask("释义：", default=back_of(old).replace("<br>", "\n"),
                                multiline=True))
        if not front or not back:
            print("词头和释义都不能为空，已取消。")
            return
        if front == old[0] and back == back_of(old):
            print("没有改动。")
            return
        if front != old[0] and any(r[0] == front for j, r in enumerate(rows) if j != i):
            print(f"单词本里已经有「{front}」，已取消。")
            return
        self.replace(header, rows, i, [front, back] + old[2:])
        if front != old[0]:
            print(f"已保存。词头改了，Anki 会把它当成一张新卡片。{ANKI_NOTE}")
        else:
            print("已保存。")

    def cmd_redo(self, arg):
        t = self.target(arg, "redo")
        if not t:
            return
        header, rows, i = t
        old = rows[i]
        result = translate(old[0])
        print(result)
        back = to_back(result)
        if not back:
            print("没有得到结果。")
            return
        if back == back_of(old):
            print("和原来的释义一样。")
            return
        if not self.confirm("用新的释义替换？[y/N] "):
            print("保留原来的释义。")
            return
        self.replace(header, rows, i, [old[0], back] + old[2:])
        print("已替换。")

    def replace(self, header, rows, i, new):
        old = rows[i]
        rows[i] = new
        write_anki(header, rows)
        self.undo_stack.append(("edit", old, new))
        if self.last == old[0]:
            self.last = new[0]

    def cmd_undo(self, arg):
        if not self.undo_stack:
            print("没有可撤销的操作。")
            return
        action = self.undo_stack.pop()
        header, rows = read_anki()
        if action[0] == "del":
            _, i, row = action
            if any(r[0] == row[0] for r in rows):
                print(f"单词本里已经有「{row[0]}」，无法恢复。")
                return
            rows.insert(min(i, len(rows)), row)
            write_anki(header, rows)
            print(f"已恢复「{row[0]}」。")
        else:
            _, old, new = action
            j = next((j for j, r in enumerate(rows) if r == new), None)
            if j is None:
                print(f"「{new[0]}」已经变了，无法撤销。")
                return
            if old[0] != new[0] and any(r[0] == old[0] for r in rows):
                print(f"单词本里已经有「{old[0]}」，无法撤销。")
                return
            rows[j] = old
            write_anki(header, rows)
            if self.last == new[0]:
                self.last = old[0]
            print(f"已撤销对「{old[0]}」的修改。")


def make_prompt():
    """用 prompt_toolkit 做输入：/ 命令补全、历史记录、可预填的编辑框。"""
    from prompt_toolkit import PromptSession, prompt
    from prompt_toolkit.completion import Completer, Completion
    from prompt_toolkit.history import FileHistory

    class SlashCompleter(Completer):
        def get_completions(self, document, complete_event):
            text = document.text_before_cursor
            if not text.startswith("/"):
                return
            if " " not in text:
                typed = text[1:].lower()
                for name, (usage, desc) in COMMANDS.items():
                    if name.startswith(typed):
                        yield Completion("/" + name, start_position=-len(text),
                                         display=usage, display_meta=desc)
                return
            name, arg = text[1:].split(" ", 1)
            if name.lower() not in WORD_COMMANDS:
                return
            arg = arg.lstrip()
            _, rows = read_anki()
            for row in reversed(rows):
                if row[0].casefold().startswith(arg.casefold()):
                    yield Completion(row[0], start_position=-len(arg))

    session = PromptSession(history=FileHistory(str(HISTORY_FILE)),
                            completer=SlashCompleter(), complete_while_typing=True)

    def read_line():
        return session.prompt("> ")

    def ask(message, default="", multiline=False):
        if multiline:
            message += "（Esc 再按 Enter 保存，Ctrl+C 取消）\n"
        return prompt(message, default=default, multiline=multiline)

    return read_line, ask


def ask_plain(message, default="", multiline=False):
    """没有终端时（如管道输入）的退路：读一行，直接回车则保留原值。"""
    answer = input(message)
    return answer if answer.strip() else default


def interactive():
    if sys.stdin.isatty() and sys.stdout.isatty():
        read_line, ask = make_prompt()
        print("输入单词或句子查询，/help 查看命令，/exit 或 Ctrl+D 退出。")
    else:
        read_line, ask = (lambda: input("> ")), ask_plain
    session = Session(ask)
    while True:
        try:
            line = read_line()
        except KeyboardInterrupt:
            continue
        except EOFError:
            break
        line = line.replace("﻿", "").strip()
        if not line:
            continue
        try:
            if line.startswith("/"):
                if not session.handle(line):
                    break
            else:
                session.lookup(line)
        except (KeyboardInterrupt, EOFError):
            print("已取消。")
        except Exception as e:
            print(f"出错：{e}", file=sys.stderr)


def main():
    if len(sys.argv) > 1:
        lookup(" ".join(sys.argv[1:]))
    else:
        interactive()


if __name__ == "__main__":
    main()
