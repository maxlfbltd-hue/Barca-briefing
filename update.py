"""一键更新入口：抓取巴塞罗那最新完赛数据并重新生成战报网页。"""

from scripts.build_site import build_site
from scripts.fetch_matches import fetch_and_update


def main() -> None:
    fetch_and_update()
    out_path = build_site()
    print("\n全部完成！你可以直接用浏览器打开以下文件预览效果：")
    print(f"  {out_path}")


if __name__ == "__main__":
    main()
