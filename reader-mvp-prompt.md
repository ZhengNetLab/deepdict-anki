# 任务：做一个「EPUB 阅读器 + AI 德汉词典」的 PWA（MVP）

在当前文件夹里从零做一个网页应用（PWA）。主要在 Pixel 10a 的 Chrome 上用，iPhone Safari 也要能用。

我读德语 EPUB 书的时候，选中一个词或一段文字，就能看到 DeepSeek 给出的释义。查过的单词按书分别保存，每本书能单独导出一个 Anki 可以导入的 txt 文件。界面用中文。工作名叫 Deepread，可以改。

## 背景和可参考的代码

我已有一个项目 `C:\Users\Xin\GitHub\deepdict-anki`。**只读参考，不要修改它。**

- `Deepdict.py`：命令行德汉词典。`SYSTEM` 是提示词，`is_sentence()` 是区分单词和句子的规则，`save_to_anki()` 是保存逻辑。
- `web/`：同一个词典的 PWA 版，跑在 Cloudflare Workers 上。`web/src/worker.js` 里有 JS 版的提示词、句子规则（`isSentence`）、背面转换（`toBack`）、Anki 表头（`ANKI_HEADER`）和导出时的引号转义（`csvField`），还有访问口令校验（Bearer + 常数时间比较）和 DeepSeek 调用。`web/public/sw.js` 是 service worker 的写法。

查词逻辑、提示词、句子规则和导出格式都和它保持一致，不要另行改进。新项目沿用同样的技术路线（Cloudflare Worker + 静态资源 + 原生 JS），但用户数据存在手机本地。

## 架构

- **后端**：一个 Cloudflare Worker，用 `assets` 提供 `public/` 下的静态文件，另外只有一个接口 `POST /api/lookup`：收到 `{ "text": "..." }`，返回 `{ "result": "..." }`。无状态，不用 KV 或 D1。
  - 提示词和调用 DeepSeek 的方式照抄 `deepdict-anki/web/src/worker.js`。在代码里注明它要和 deepdict-anki 的哪几处保持同步。
  - Secrets：`DEEPSEEK_API_KEY`、`APP_TOKEN`（访问口令，每个请求带 `Authorization: Bearer <口令>`）。
  - 模型名用 `vars.MODEL` 配置，默认值跟 `deepdict-anki/web/wrangler.jsonc` 里的一致。
  - API key 只在 Worker 里，绝不能出现在前端。查询最长 500 字，和现在一样。
- **前端**：原生 JS + ES modules，不用框架，尽量免构建。EPUB 渲染用 foliate-js（https://github.com/johnfactotum/foliate-js ，MIT）。下载后放进 `public/vendor/`（固定版本，附上许可证），运行时不依赖任何 CDN。我在中国大陆，CDN 不一定连得上。
- **数据**：全部存在浏览器的 IndexedDB 里：书的文件和元数据（书名、作者、封面、阅读位置），以及每本书各自保存的单词（正面、背面、保存时间）。书不上传到服务器。启动时调用 `navigator.storage.persist()`，降低被浏览器清掉的风险。

## 功能

### 1. 书架

- 从手机文件里导入 `.epub`。只支持没有 DRM 的 EPUB，打不开的书要给出明确提示，不要只显示空白页。
- 显示封面、书名、阅读进度和这本书已保存的单词数。
- 每本书可以删除，可以导出它的 Anki 文件（见第 4 节）。删除书时，这本书保存的单词也一起删掉，删除前要确认。

### 2. 阅读

- **全屏**：打开书时调用 Fullscreen API（`document.documentElement.requestFullscreen()`）进入全屏，把浏览器地址栏、工具栏和系统状态栏都隐藏起来。点书打开本身就是用户手势，可以直接调用。回到书架时退出全屏。如果阅读时被系统退出了全屏（比如 Android 的返回手势），下次点正文时重新进入。
  - iPhone 的 Safari 不支持对网页元素全屏。添加到主屏幕后，应用以独立窗口打开，也没有 Safari 的地址栏。manifest 用 `"display": "standalone"`，页面用 `viewport-fit=cover`，并处理好刘海和底部的安全区。
- 分页阅读。点左右边缘或左右滑动翻页。目录跳转。自动记住阅读位置。
- 设置：字号、行距、浅色或深色主题（默认跟随系统，可手动切换）。
- 点正文中间显示或隐藏工具栏。工具栏里有：返回书架、目录、阅读设置、导出这本书的 Anki 文件。

### 3. 选词查词

和 deepdict-anki 现在的行为完全一样，只是输入方式从打字变成在书里选中文字。

- 长按选中一个词（系统默认行为），拖动选区手柄可以扩大到短语或句子。选区停止变化后自动查询。要加防抖，拖动手柄的过程中不要连续发请求。
- **正面 = 选中的文字**：去掉首尾的空白、标点和引号（比如 `„Haus“,` 变成 `Haus`），中间的空白合并成一个空格。
- 把正面原样发给 `/api/lookup`。不附带上下文，不做原形还原，不用 JSON，结果就是 DeepSeek 返回的纯文本。
- 结果在底部弹出（bottom sheet），显示选中的文字、DeepSeek 的结果和保存状态，不要挡住选区所在的那一行。下滑或点弹窗外面关闭。
- **查完自动保存到当前这本书**，规则和 deepdict-anki 一样：
  - 按 `is_sentence` 规则算句子的，不保存，显示「句子，不保存」。
  - 这本书里已经有相同正面的，不保存，显示「本书已有」。比较时区分大小写，所以 `Essen` 和 `essen` 算两个词。
  - 其余的保存，显示「已保存」。
  - **背面 = DeepSeek 的结果**，按 `toBack` 处理：去掉空行，每行首尾去空白，换行转成 `<br>`，Tab 换成空格。
- 刚保存的词，弹窗里有一个「不保存」按钮，点了就撤销这次保存。用来处理选错的情况。

### 4. 导出 Anki 文件（每本书单独一个）

- 每本书单独导出，文件里只有这本书保存的单词。不同的书不共用文件，也不共用牌组。
- 文件名用书名，例如 `Die Verwandlung.txt`。文件名里不允许的字符要替换掉。
- 格式和 deepdict-anki 一致，只有牌组那一行不同，是 `Deutsch::Deepdict::<书名>`。书名里的 `::`、Tab 和换行要替换掉，不然 Anki 会把它们当成子牌组的分隔或者字段的分隔。文件开头是这几行表头：

  ```
  #separator:tab
  #html:true
  #notetype:Basic
  #deck:Deutsch::Deepdict::Die Verwandlung
  #tags column:3
  ```

  之后每个单词一行，正面、背面、`deepdict` 三个字段，用 Tab 分隔。字段里有 `"`、Tab 或换行时，按 Python `csv.writer` 的默认规则加引号（参考 `csvField`）。按保存时间从早到晚排列。
- 在 Android 上用 Web Share 分享这个文件，不支持时退回普通下载。
- 一本书一个词都没保存时，导出按钮不可用。

### 5. PWA

- 有 manifest 和 service worker，能安装到 Pixel 和 iPhone 的主屏幕。
- 离线时能打开应用、读已经导入的书。只有查词需要联网。
- 第一次打开时要求输入访问口令，存在本机，可以在设置里修改。

## 不在 MVP 里

PDF 和 MOBI、带 DRM 的书、单词列表页和复习功能、查词时附带上下文或还原原形、查词结果缓存、备份和恢复、多设备同步、高亮和笔记。

## 注意事项

- 主要设备是 Pixel 10a，以竖屏单手操作为主，按钮要够大。
- 选词和翻页的手势不能冲突：长按或拖动是选词，点左右边缘是翻页，点中间是切换工具栏。
- `*.workers.dev` 在大陆经常打不开。README 里要说明怎么绑定自己的域名（参考 deepdict-anki 的 README）。
- 初始化 git 仓库。`.gitignore` 排除 `node_modules/`、`.wrangler/`、`.dev.vars`。提供 `.dev.vars.example`。
- README 用英文写（和 deepdict-anki 一致），内容包括：功能、本地开发（`npm run dev`）、部署步骤（`wrangler login`、`wrangler secret put`、`wrangler deploy`）、在 Pixel 和 iPhone 上安装、把导出的文件导入 Anki 的步骤。
  - 导入步骤里要写明：**Match scope** 选 **Notetype and deck**，**Existing notes** 选 **Update**。否则两本书里都存过的同一个词会被 Anki 当成同一张笔记，后导入的会覆盖先导入的。

## 怎么验证

- 用一本公版德语 EPUB 测试，比如 Project Gutenberg 上卡夫卡的 *Die Verwandlung*。
- 在浏览器里用手机尺寸的视口实际走一遍：导入书 → 打开 → 翻页 → 选中一个词（显示「已保存」）→ 再选同一个词（显示「本书已有」）→ 选中一句话（显示「句子，不保存」）→ 点「不保存」撤销一个词 → 导出。
- 导入两本书，在两本书里都保存同一个词，分别导出。检查每个文件只有这本书的词，牌组名也各自不同。
- 导出的 txt 除了牌组那一行，和 deepdict-anki 的格式一致：表头、Tab、引号规则、`deepdict` 标签。
- 给纯函数写几个简单测试：正面的清理（首尾标点、引号、空白）、`isSentence`、`toBack`、导出格式、文件名和牌组名的处理。
- 全屏和安装到主屏幕的效果在桌面浏览器里模拟不出来。做完后列一个清单，写明哪些要我在 Pixel 和 iPhone 上亲自确认。
- 本地用 `wrangler dev` 跑通即可。部署需要我登录 Cloudflare，做完后告诉我部署步骤，我自己来。
