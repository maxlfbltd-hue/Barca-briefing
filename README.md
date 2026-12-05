# 巴塞罗那自动全场简报站（零服务器免费版）

每当巴塞罗那（FC Barcelona）踢完一场比赛，自动抓取比分、进球时间线和全场技术统计，生成美观的中文战报网页，供你和 2～3 位朋友直接通过链接浏览。

## 项目结构

```text
barca-briefing/
├── update.py                            # 一键运行入口（抓取数据 + 生成网页）
├── scripts/
│   ├── fetch_matches.py                 # 自动抓取巴萨最新完赛数据并生成中文简报
│   └── build_site.py                    # 将数据渲染为网页 docs/index.html
├── data/
│   └── matches.json                     # 已保存的历史完赛数据
├── docs/                                # 最终网页目录（GitHub Pages 直接发布这里）
│   ├── index.html                       # 战报主网页
│   └── assets/style.css                 # 红蓝主题样式表
└── .github/workflows/
    └── update-briefing.yml              # GitHub Actions 定时自动更新配置（关机也能跑）
```

## 1. 在本地预览效果

在项目根目录运行：

```bash
python update.py
```

运行完成后，用浏览器打开 `docs/index.html` 即可查看最新巴萨全场简报。

## 2. 免费发布成网页链接（关机也能自动更新）

不需要买服务器，也不需要买域名，按以下 4 步就能免费上线：

1. 注册并登录免费的 [GitHub](https://github.com) 账号，新建一个公开仓库（例如命名为 `barca-briefing`）。
2. 把本文件夹里的所有文件上传到这个仓库里。
3. 开启免费网址（GitHub Pages）：
   - 进入仓库的 **Settings → Pages**
   - 在 **Source** 选择 `Deploy from a branch`
   - 分支选 `main`，文件夹选 `/docs`，点击 **Save**
   - 等待约 1 分钟，页面上方会出现你的专属网址：`https://你的用户名.github.io/barca-briefing/`，直接发给朋友就能看！
4. 开启关机自动更新（GitHub Actions）：
   - 进入仓库的 **Actions** 页面，点击启用 workflow（`自动更新巴塞罗那全场简报`）。
   - 以后每隔 2 小时会自动检查一次巴萨有没有新完赛的比赛；你也可以随时点 **Run workflow** 手动立刻更新一次。

## 3. 后续可以怎么升级？

- **接入 AI 深度球评**：在 `scripts/fetch_matches.py` 的 `generate_chinese_briefing()` 函数里接入大模型 API，把数据战报升级成更生动的战术点评。
- **赛后消息提醒**：在 GitHub Actions 里加一步，把最新战报链接推送到飞书/钉钉/微信群或邮箱。
