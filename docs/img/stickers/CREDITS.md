# 貼紙來源說明

- 生成工具：Google Gemini（Nano Banana 3；寫提示詞，Gemini 生成，再從中挑選）
- 日期：2026-12-10（原圖放入 `assets_src/illustrations/` 的日期）
- 處理：`docs/make_stickers.py`（在 v3）把兩張 3×3 的貼紙圖切成 18 張，去掉外圍白底、加白色描邊，最長邊縮到 420px，轉 WebP。**沒有修改圖案內容**；圖中沒有文字
- 原圖：保留在開發用 v3 資料夾的 `assets_src/illustrations/`（不放進這個專案）

| 原始檔名 | 切出來的檔案（由左到右、由上到下） |
|---|---|
| `Gemini_Generated_Image_6469x16469x16469.jpeg` | `apartment` 老公寓、`tower` 電梯大樓、`townhouse` 透天厝、`rooftop` 頂樓加蓋、`room` 雅房內部、`bathroom` 浴室、`railway` 平交道、`breakfast` 早餐店、`scooter` 機車停車格 |
| `Gemini_Generated_Image_msie2pmsie2pmsie.jpeg` | `toolbox` 工具箱（修繕）、`contract` 合約、`fire` 滅火器與逃生指示、`meter` 電表、`window-leak` 窗框漏水、`thin-wall` 聲音穿過薄牆、`door-music` 傳出音符的房門、`deposit` 押金信封、`cockroach` 卡通蟑螂 |

## 用在簡報哪裡

| 頁面 | 貼紙 |
|---|---|
| 看屋篇 | `rooftop`、`fire`、`scooter`（對應頂樓加蓋、滅火器、停車位） |
| 入住篇（三） | 屋況 `window-leak`、衛浴 `bathroom`、電費 `meter`、修繕 `toolbox`、周邊環境 `railway`＋`breakfast`＋`cockroach` |
| 第二篇章節頁 | `apartment`、`tower`、`townhouse`、`rooftop`（遊戲裡的四種建物） |
| 八類風險表 | 電費 `meter`、漏水 `window-leak`、隔音 `thin-wall`、周邊 `railway`、鄰居 `door-music`、押金 `deposit`、契約 `contract`、修繕 `toolbox` |
| 看屋限時、鄰居獨立一類 | `room`＋`bathroom`、`thin-wall`＋`door-music` |

## 提示詞

兩張圖開頭用同一段風格描述：

```text
Flat vector sticker icons, simple geometric shapes, thick rounded dark brown outlines, no gradients, no shadows, minimal detail, cute and friendly. Limited color palette: cream #FBF3E4, brick red #C8331F, olive green #3B6D11, warm amber #FAC775, warm gray #888780, dark brown outline #4A3B2C. Pure white background #FFFFFF, each icon separated with generous white space, no text, no letters, no numbers.
```

### 第一張（建物與場景）

```text
A 3x3 grid sheet of 9 separate icons, Taiwan-themed:

an old 4-story Taiwanese apartment building with iron window grilles;
a modern high-rise residential tower with an elevator symbol on the front;
a narrow Taiwanese townhouse (透天厝), 3 floors;
a corrugated metal rooftop addition on top of a building;
a small studio room interior seen from the front: single bed, desk, small window;
a small bathroom: toilet, shower head, small exhaust fan;
a railway crossing with striped barrier arm and warning lights;
a Taiwanese breakfast shop stall with an awning, a griddle and steaming buns;
a parking space marked with white lines with a scooter parked in it.
```

### 第二張（八類風險與物件）

```text
A 3x3 grid sheet of 9 separate icons:

a toolbox with a wrench and screwdriver (repairs);
a rental contract document with a red seal stamp and a pen;
a red fire extinguisher next to a green emergency exit sign showing a running figure and an arrow, no letters;
an electricity meter with a lightning bolt;
a window frame with water drops leaking down;
a thin wall with sound waves passing through;
an apartment door with music notes coming out;
a stack of coins and banknotes in an envelope (deposit);
a cartoon cockroach, cute, not realistic.
```
