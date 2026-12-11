# 插圖來源說明

- 生成工具：Google Gemini（Nano Banana 3；由作者撰寫提示詞並挑選結果）
- 日期：2026-12-10（原圖放入 `assets_src/illustrations/` 的日期）
- 處理：Claude Code 只做了重新命名和格式轉換（縮成寬 1600px，轉 WebP，品質 85），**沒有修改畫面內容**。圖中沒有文字，簡報上的對白與擬聲詞是另外用 HTML／CSS 疊上去的。
- 原圖：保留在開發用 v3 資料夾的 `assets_src/illustrations/`（不放進這個專案）。

| 檔名 | 原始檔名 | 畫面內容 | 用在簡報哪一頁 |
|---|---|---|---|
| `characters.webp` | `Gemini_Generated_Image_t5ttaut5ttaut5tt.jpeg` | 三個角色並排：藍上衣背包學生、花上衣拿手機和鑰匙的房東、橘色帽 T 抱吉他的鄰居 | AI 協作說明（角色設定圖範例） |
| `cover.webp` | `Gemini_Generated_Image_ll4l6nll4l6nll4l.jpeg` | 黃昏的老公寓，門口貼紅紙，房東在二樓窗戶揮手，學生背著背包抬頭看 | 封面 |
| `neighbor_singing.webp` | `Gemini_Generated_Image_ajifvhajifvhajif.jpeg` | 夜晚兩個房間剖面，左邊鄰居抱吉他對麥克風唱歌，右邊學生用枕頭壓頭；牆上時鐘約 3 點 | 動機 3b（鄰居與房東篇） |
| `cockroach.webp` | `Gemini_Generated_Image_l0udf5l0udf5l0ud.jpeg` | 夜晚房間，學生站在椅子上拿拖鞋，地上兩隻卡通蟑螂，窗外是拉下鐵捲門的店面 | 動機 3a（屋況篇） |

## 提示詞

每張圖的提示詞開頭都用同一段風格描述：

```text
Flat vector illustration, soft muted warm colors, simple rounded shapes, minimal shading, clean lines, cozy and slightly humorous, no text, 16:9
```

場景類的圖片（cover、neighbor_singing）結尾另外加上同一段場景設定：

```text
Setting: Taiwan, Tainan, old apartment buildings, iron window grilles, ceramic floor tiles, typical Taiwanese student rental room.
```

### characters（角色設定圖）

```text
Character reference sheet on a plain light background, three characters standing side by side, full body, front view:
the main character: a Taiwanese college student, about 20 years old, short black hair, light blue T-shirt, jeans, canvas backpack, friendly but a bit naive expression;
a landlord: a middle-aged Taiwanese woman, curly short hair, flower-pattern blouse, holding a smartphone and a ring of keys, big salesy smile;
a neighbor: a college-age guy, messy hair, orange hoodie, holding an acoustic guitar.
Consistent proportions, no text.
```

### cover

```text
Use the characters from the reference image. The main character stands in front of an old 4-story Taiwanese apartment building at dusk, looking up nervously. A red "for rent" paper sign is taped on the door (blank red paper, no characters). The landlord leans out of a 2nd floor window with a big smile, waving.
```

### neighbor_singing

```text
Use the characters from the reference image. Cross-section view of two adjacent rooms separated by a thin wooden partition wall, at night (dark blue tones, desk lamp light). Left room: the neighbor sings loudly with eyes closed, holding the guitar and a microphone, musical notes flying, some notes cracked and jagged to show off-key singing. Visible sound waves pass through the wall. Right room: the main character lies in bed pressing a pillow over his head, eyes squeezed shut in pain, comic stress marks. A wall clock showing about 2:47 (clock hands only, no numbers).
```

（生成結果的時鐘指在約 3 點整，簡報疊字寫「凌晨三點」，對齊圖中實際時間。）

### cockroach

完整提示詞未收錄。畫面主題：住一樓容易有蟑螂（夜晚的一樓房間，學生站在椅子上拿拖鞋，地上兩隻卡通蟑螂）。

另外，作者也寫過一段「牆面油漆起泡、露出壁癌，浴室沒有窗戶」的提示詞，但沒有採用這張圖；壁癌與浴室潮濕的經驗在簡報動機頁只用文字呈現。
