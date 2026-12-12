# Lecture Asset 0.2.0（37.1）内部预览

2026-12-13 · [草稿 PR #27](https://github.com/Zhangsfish/lecture-asset/pull/27) · 仅限本人内部 TestFlight 组

TestFlight 内打开 Lecture Asset，点“更新”即可。保留现有安装和旧任务。建议先看多选、检查页序和导出页面。**如曾在归档后编辑原照片，不要用旧任务执行“删除源照片”**。旧版没有保存源照片的历史修改时间。

## 新版有什么变化

1. 选图页的竖屏 iPhone 网格改成三列，底部持续显示数量和下一步。进入检查页后，页码和移除按钮位于图片下方，整张幻灯片都能看到。
2. 生成页用本次任务的一张小封面识别这批照片。先生成 JPEG，再由用户启动归档。ZIP 与 PDF 分开呈现，分享、在外部保存和清理有独立的状态与确认。
3. 不在打开相册时把全部资产转换成数组。回到前台和冻结顺序前复查已选项目。修复一页损坏的 JPEG 后，仍会标出其余坏页。修复前先撤销受影响的 OCR 和旧分享凭据。
4. 新处理的照片在私有任务里记录 PhotoKit 修改时间。清理前比对该时间和实况类型。取消后可重新检查，仍需重新发起删除并确认。归档内没有新增这些信息。

[界面与安全复核、旧任务和撤权边界](AUDIT.md) · [简中截图](UI-zh.jpg) · [英文截图](UI-en.jpg)

## 构建和验证

| 项目 | 证据 |
| --- | --- |
| 基线 | `a0c925fc4120f39ef47df69b5874814189e13f94` |
| 经过测试、签名与上传的代码 | `6350493e4b1f47bfe9186eea170d3e00531cde3e` |
| App 目录 Git tree | `f17bca5ca8db27a6336d18843228942a0b594f60` |
| [Release 和内测上传](https://github.com/Zhangsfish/lecture-asset/actions/runs/49001175776) | SelectionCore 6，ArchiveCore 10，Release 宿主测试 13，全部通过。双语词条各 146。发布工具另有 9 项本地回归通过 |
| [iPhone 和 iPad 权限回归](https://github.com/Zhangsfish/lecture-asset/actions/runs/48999659836) | 各 14 项通过，含中英文拒绝、有限、全部授权和重开。该次早于检查页缩略图调整，权限路径一致 |
| [双语模拟器实拍](https://github.com/Zhangsfish/lecture-asset/actions/runs/49006385063) | `a34a14717a4c069755f5fb5f4d6da722c083cf49`，与签名版的 App、AppResources、Packages、工程规格和 schema 无差异。两次 12 页测试通过。英文还打开并取消系统分享，删除入口仍锁定。[8 张原始截图与校验值](captures.json) |
| 分发签名 | Apple Distribution，标识、团队、profile 有效期与禁止调试检查通过。签名 App 无年龄 entitlement，profile 仍允许该能力。App 和 ZIPFoundation 隐私清单均在 IPA 中 |
| IPA SHA-256 | `f2afe301ba2ebee7b5031a358020bfd1c3bb4dcbe473028018b74fe0c7346c3d`，验证及上传前均重新核对 |
| Apple 读回 | 2026-12-13 01:42（上海）0.2.0 (37.1) 为 `VALID`、`INTERNAL_ONLY`。现有一名测试员的内部组已关联，`IN_BETA_TESTING`。未新增测试员或开启外部测试 |
| 证据 | [机器可读结果](TEST_RESULTS.json) · [环境、命令和失败尝试](ENVIRONMENT.md) |

## 《下课以后》 / After class

24 秒，1080 × 1920，60 fps。讲座照片盖住相册里的生活照，收成一本 PDF 和一个带拉链的资料包。归档交给外部 AI 后，示例报告回到对应的页图。保存后由用户决定清理，结尾回到开场的生活照。

影片沿用上一版核过的中英文男声，重新编曲、设计画面与拟音。另有两条无旁白版，保留节拍和音效。课堂、生活素材和外部 AI 回复均为示意，不宣称产品内置模型、自动保存或自动删除。片尾商店码指向已有产品页，不能安装内测版。完整片和离线看片页仅在本机交付。

[中文关键帧](../../marketing/video/v3/review/contact-zh.jpg) · [英文关键帧](../../marketing/video/v3/review/contact-en.jpg) · [影片来源与生成命令](../../marketing/video/v3/README.md)

解码核对了四条 MP4 的帧数、时长和音轨。两种混音的视频码流完全一致。旁白版分语言从头试听，并与原始混音逐秒比对，测得偏移 0 个采样。落版第 1170 帧和第 1439 帧均可解出对应地区的 App Store 链接。预览页在本机 Chrome 的 320、390、900、1440 像素宽度下验证了播放、跳转、语言与音轨切换、新旧截图以及下载链接。该检查不代表已经通过社交平台二次压缩测试。

[旁白版解码记录](../../marketing/video/v3/review/film-checks.json) · [无旁白版解码记录](../../marketing/video/v3/review/music-checks.json)

## 范围

未运行用户真机安装、真实删图、跨设备传输或 200 页压力测试。没有修改商店文案、截图、地区、价格、年龄问卷或线上版本，没有送审、合并或公开投放。内测可安装不表示正式发行已获批准。
