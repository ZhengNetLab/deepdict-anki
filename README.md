# deepdict-anki

A tiny German ⇄ Chinese command-line dictionary powered by the DeepSeek API.
Every word you look up is also saved to a file that Anki can import, so you can review your lookups as flashcards.

- **German → Chinese** and **Chinese → German**, detected automatically
- **Words**: a one-line definition. Nouns include their article and plural, verbs their past tense and past participle. A short example sentence with its translation comes last.
- **Sentences**: only the translation
- **Anki export**: words go into `anki/deepdict.txt`. Sentences and repeat lookups are skipped.

## Setup

Requires Python 3.8+.

```bash
pip install openai python-dotenv prompt_toolkit
```

Create a `.env` file next to `Deepdict.py`:

```
DEEPSEEK_API_KEY=your-key-here
```

The key is loaded from the script's own folder, so the tool works from any working directory.

## Usage

Look up a single word or sentence:

```bash
python Deepdict.py Haus
```

```
das Haus, die Häuser：房子
Das Haus ist groß. 这房子很大。
```

Run it with no arguments for interactive mode. Type one query per line. Type `/exit` or press `Ctrl+D` to quit:

```bash
python Deepdict.py
```

Interactive mode keeps a history of your input, which you can browse with the ↑ and ↓ keys. The history is saved in `.deepdict_history` next to the script.

### Managing words

In interactive mode, a line that starts with `/` is a command, not a query. When you type `/`, a menu of commands appears. After `/del `, `/edit ` or `/redo `, press `Tab` to complete a word from your list.

| Command | What it does |
|---------|--------------|
| `/list` | Show the 20 newest words. `/list5` or `/list 5` shows the 5 newest, `/list all` shows every word. |
| `/find Haus` | Search fronts and backs, ignoring case |
| `/del Haus` | Delete a word, after you confirm with `y` |
| `/edit Haus` | Edit the front and the back. Both open with the current text filled in. In the back, `Enter` starts a new line, and `Esc` then `Enter` saves. `Ctrl+C` cancels. |
| `/redo Haus` | Look the word up again and show the new result. Type `y` to replace the old back with it. |
| `/undo` | Undo the last delete, edit or redo. You can undo several steps in a row. The undo history is lost when you quit. |
| `/help` | List the commands |
| `/exit` | Quit |

- Leave out the word after `/del`, `/edit` or `/redo` and the command acts on the word you just looked up. For example, look up `Haus`, then type `/redo` if you don't like the result.
- A word must match a front exactly. If no front matches, a front that differs only in case is used, as long as there is only one.
- You can shorten a command to any prefix that matches only one command, such as `/li5` for `/list5`.
- Every change rewrites `anki/deepdict.txt`. The new file is written to a temporary file first, so an error can't leave the original half-written.

On Windows, `Deepdict.bat` wraps the script. Put this folder on your `PATH` and you can run `deepdict Haus` from anywhere. It finds `Deepdict.py` relative to its own location, so it keeps working if you move or clone the project.

## Anki export

Each word lookup is appended to `anki/deepdict.txt`. The folder and file are created on the first save. The file is tab-separated, UTF-8, and starts with Anki header lines:

```
#separator:tab
#html:true
#notetype:Basic
#deck:Deutsch::Deepdict
#tags column:3
Haus	das Haus, die Häuser：房子<br>Das Haus ist groß. 这房子很大。	deepdict
```

| Field | Content |
|-------|---------|
| Front | Your query, exactly as typed (with extra whitespace collapsed) |
| Back  | The dictionary result, with line breaks turned into `<br>` |
| Tags  | `deepdict` |

**What gets saved**

- **Sentences are skipped.** A query counts as a sentence if it contains punctuation (`. ! ? , ; :` or the Chinese equivalents), has more than 3 words, or has more than 8 Chinese characters. Short phrases such as `das Haus` or `sich freuen` are still saved.
- **Duplicates are skipped.** A query is skipped if the same Front already exists in the file. The check is case-sensitive, so `Essen` and `essen` are different entries.

### Importing into Anki

1. In Anki, choose **File → Import** and select `anki/deepdict.txt`.
2. The header lines set the note type, deck (`Deutsch::Deepdict`), and tags for you. Set **Existing notes** to **Update**.
3. Click **Import**.

You don't need to empty the file after importing. When you re-import the growing file, Anki matches notes by their first field. **Update** copies backs you changed with `/edit` or `/redo` into those notes and keeps your review progress.

Some changes don't carry over to Anki:

- **Deleting a word** removes it from the file but not from Anki. Delete the card in Anki yourself.
- **Changing a front** makes Anki treat the word as a new note. The note with the old front stays in Anki until you delete it there.

## Web app (iPhone)

`web/` holds the same dictionary as a small web app you can add to your iPhone home screen. It runs on Cloudflare Workers, which is free for personal use. The DeepSeek key stays on the server, and every request needs a passphrase you choose.

- Same prompt, sentence rule, and duplicate check as the CLI. Words are saved to a list on the server.
- **Export Anki file** gives you a `deepdict.txt` in the same format as the CLI. On iPhone it opens the share sheet, so you can save it to Files or AirDrop it to your computer.
- **Add to AnkiMobile** creates the card directly in AnkiMobile, if you have it installed.
- `https://<your-app>/?q=Haus` looks a word up straight away. You can use this from an iOS Shortcut in the share sheet.

### Deploy

Requires Node.js 18+ and a free Cloudflare account.

```bash
cd web
npm install
npx wrangler login
npx wrangler kv namespace create DEEPDICT
```

Copy the `id` that the last command prints into `kv_namespaces` in `web/wrangler.jsonc`. Then set the two secrets. Wrangler prompts for each value. For `APP_TOKEN`, choose a long passphrase.

```bash
npx wrangler secret put DEEPSEEK_API_KEY
npx wrangler secret put APP_TOKEN
npx wrangler deploy
```

`deploy` prints the app's URL, such as `https://deepdict.<your-subdomain>.workers.dev`. On your iPhone:

1. Open the URL in Safari.
2. Tap **Share → Add to Home Screen**.
3. Open the app and enter your `APP_TOKEN`. It is stored only on that device.

> **In mainland China** `*.workers.dev` addresses are often unreachable. If the page won't load, add a domain you own to Cloudflare and attach it to the Worker under **Workers & Pages → deepdict → Settings → Domains & Routes**.

### Local development

```bash
cd web
cp .dev.vars.example .dev.vars   # then fill in both values
npm run dev
```

The app runs at `http://localhost:8787`. Locally, saved words go to a local store under `web/.wrangler/` and never reach the deployed list.

### Moving words into Anki

The web list and `anki/deepdict.txt` from the CLI are separate. Import both files into Anki. Anki matches notes by their first field, so a word you looked up in both places stays one card.

## Configuration

These live at the top of `Deepdict.py`:

- `SYSTEM`: the prompt that sets the output format
- `model`: the DeepSeek model, `deepseek-flash` by default
- `ANKI_FILE` / `ANKI_HEADER`: where the export goes, plus the deck and note type
- `is_sentence()`: the rule that separates words from sentences

The web app keeps its own copies of `SYSTEM`, `ANKI_HEADER`, and the sentence rule in `web/src/worker.js`. If you change them in one place, change them in the other too. Its model is set by `MODEL` in `web/wrangler.jsonc`.
