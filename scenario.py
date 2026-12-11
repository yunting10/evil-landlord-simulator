"""情境資料：房東個性、建物類型、八類風險的不同版本。

每一局開始時隨機抽一組（同一局內固定不變），讓每次看屋的房東與屋況不同。
- 風險版本 kind="risk"：房子真的有問題，房東會含糊帶過，被追問才承認。
- 風險版本 kind="ok"：其實沒問題，房東會正常回答（玩家仍要問了才知道）。
- 每個風險的第 0 版為「經典情境」，fresh_state() 預設使用，供測試重現。
- 風險版本的 wiki：結算時附上的相關規定（摘自 knowledge/wiki 的頁面，只寫原文有的內容）。
- 建物的 exclude：和這種建物矛盾、不會抽到的風險版本（例如頂加沒有「樓上管線漏水」）。
- 房東個性與建物的 details：覆寫 property_details.DETAILS 的答案，優先順序：個性 > 建物 > 預設。
此檔內容屬隱藏資訊，除結算報告外不得顯示給玩家。
"""
import random

MIN_RISKY = 2      # 每局至少幾項真的有問題
OK_CHANCE = 1 / 3  # 每項風險抽到「其實沒問題」版本的機率（之後再檢查 MIN_RISKY）
# 月租三個價位（2026-12-09 使用者確認）：每局隨機抽一個。偏低＝低於行情 P25（market.py），
# 抽到偏低時「周邊環境」「鄰居」抽到有問題版本的機率提高到 75%（便宜得可疑）。
PRICE_TIERS = ("low", "fair", "high")
CHEAP_SUSPECT_KEYS = ("surroundings", "neighbors")
CHEAP_RISK_CHANCE = 0.75

# decline：租客禮貌婉拒時，房東的固定回應（不呼叫模型）
PERSONAS = {
    "pushy": {
        "name": "推銷型房東",
        "style": "精明、愛推銷，常說「很搶手」「大家都這樣」，想讓租客今天就付訂金。",
        "opening": "這間{kind}月租 {rent} 元，押金兩個月。很搶手喔，今天要不要先決定？有什麼問題趕快問。",
        "decline": "好啦不勉強，不過這間真的很搶手，你之後回來可能就租掉了喔。",
        "details": {},
    },
    "oldschool": {
        "name": "老派阿伯房東",
        "style": "六十幾歲的老房東，講話直、有點不耐煩，常說「我租房子幾十年了」「年輕人問題真多」，"
                 "覺得合約、法規很麻煩，口頭講好就好。",
        "opening": "月租 {rent}，押金兩個月啦。我租房子幾十年了，沒在騙人的，你看看有什麼要問的。",
        "decline": "沒關係啦，租房子本來就看緣分，你再多看看。",
        "details": {"subsidy": "補助那個我不太懂啦，你要申請就自己去弄，要我蓋章我就蓋，但戶籍不給遷喔。"},
    },
    "smooth": {
        "name": "客氣打太極房東",
        "style": "四十歲左右、說話客氣有禮貌，但遇到不利的問題會很有技巧地轉移話題或講場面話，"
                 "例如「這個我們都可以討論」「你放心啦」。",
        "opening": "你好你好，這間{kind}月租 {rent} 元，押金兩個月。慢慢看沒關係，有任何問題都可以問我喔。",
        "decline": "沒問題沒問題，謝謝你特地跑一趟，之後有需要再跟我聯絡喔。",
        "details": {"subsidy": "可以呀，要申請的話我配合提供資料，租金一樣，這個沒問題。"},
    },
    "busy": {
        "name": "忙碌上班族房東",
        "style": "三十幾歲的上班族，房子是家裡的，一邊回工作訊息一邊帶看，講話簡短、想快點結束，"
                 "常說「應該沒問題吧」「有事再 LINE 我」，很多細節自己也沒仔細管。",
        "opening": "嗨，月租 {rent}，押金兩個月。我等等還要回公司，有問題就趕快問喔。",
        "decline": "OK 了解，那我先回公司了，掰。",
        "details": {
            "subsidy": "租屋補助喔？可以啊，你要什麼資料再 LINE 我，我有空就幫你弄。",
            "landlord": "房子是我爸媽的，現在我在管；我平常要上班，有事傳 LINE，通常晚上才會回。",
            "viewing": "要再來看可以，但我只有週末有空，你先 LINE 我約時間。",
        },
    },
    "sublandlord": {
        "name": "二房東",
        "style": "二十幾歲、很好聊的二房東，自己跟屋主租下整層再分租，常說「我也是租的啦」"
                 "「屋主那邊我去講就好」，不利的事情喜歡推給屋主。",
        "opening": "哈囉，這間{kind}月租 {rent}，押金兩個月。我也住附近啦，有什麼問題都可以問我。",
        "decline": "了解～沒關係啦，之後有想法再 LINE 我。",
        "details": {
            "landlord": "我是二房東啦，整層跟屋主租下來再分租，屋主住外縣市；有事找我就好，傳 LINE 我很快回。",
            "discount": "租金是跟屋主算好的，我最多每個月幫你少 100 啦。",
            "subsidy": "補助喔，這個我要先問屋主耶，我是分租的，要屋主同意才比較好辦，我再幫你問問看。",
        },
    },
}

# details：覆寫 property_details.DETAILS 的 answer（沒寫的沿用預設＝老公寓版本）
# exclude：{風險 key: [不會出現的版本 index]}
BUILDINGS = {
    "old_apartment": {
        "name": "老公寓四樓雅房",
        "kind": "雅房",
        "rents": {"low": 4500, "fair": 5800, "high": 7500},
        "details": {},
        "exclude": {"electricity": [4]},   # 台電台水自繳是整層出租專用
    },
    "elevator": {
        "name": "電梯大樓八樓雅房",
        "kind": "雅房",
        "rents": {"low": 4800, "fair": 6500, "high": 8500},
        # 八樓聽到巷口熱炒店太牽強（2026-12-06 實測回饋）；八樓也聞不太到隔壁早餐店油煙
        "exclude": {"electricity": [4], "surroundings": [1, 2]},
        "details": {
            "building": "這是有電梯的社區大樓，房間在八樓，一樓有管理員；不是頂樓加蓋。",
            "room": "房間大概五坪，有對外窗，採光很好。",
            "bathroom": "這戶隔成三間雅房，共用一套衛浴；浴室有一扇對外小窗，也有抽風機。"
                        "清潔阿姨每週來打掃一次公共區域跟浴室。",
            "laundry": "這層電梯旁邊有一台共用洗衣機，不用錢，衣服晾在陽台；沒有烘衣機。",
            "fees": "每個月就是房租加電費，水費固定 100，管理費跟網路都包在房租裡了。",
            "trash": "垃圾拿到地下室的垃圾集中區就好，每天都可以丟，不用追垃圾車。",
            "security": "大樓有管理員跟門禁磁扣，房門一把鑰匙，各樓層都有監視器。"
                        "要換房門鎖可以，自己出錢，退租時換回原本的鎖。",
            "heater": "熱水器是瓦斯的，裝在工作陽台外側（室外），瓦斯費包在房租裡。",
            "fire": "大樓每層都有滅火器、灑水頭跟緊急照明，每間房有住警器；逃生梯在電梯旁邊，管委會每年做消防檢查。",
            "parking": "地下室有機車位，一個月 300，要排隊；汽車位沒有出租。",
            "neighbors": "這戶另外兩間住的是學生跟一位上班族。",
            "location": "走路到捷運站五分鐘，到學校搭公車大概十五分鐘，樓下就有超商。",
            "pests": "大樓比較少蟲，管委會每季會消毒一次。",
        },
    },
    "townhouse": {
        "name": "透天厝三樓雅房",
        "kind": "雅房",
        "rents": {"low": 4500, "fair": 6000, "high": 7500},
        "exclude": {"electricity": [4]},
        "details": {
            "building": "這是四層樓的透天厝，隔成分租雅房，房間在三樓，沒有電梯；不是頂樓加蓋。",
            "room": "房間大概四坪，有對外窗。",
            "bathroom": "三樓兩間房共用一套衛浴；浴室沒有窗戶，有裝抽風機，洗完澡記得開。"
                        "公共區域跟浴室我每兩週請人打掃一次。",
            "laundry": "三樓樓梯口有一台共用洗衣機，不用錢，衣服晾在四樓陽台。",
            "parking": "一樓騎樓可以停機車，不用錢；汽車沒有位子。",
            "neighbors": "整棟五間雅房，大部分是附近的學生，還有一位上班族。",
            "location": "騎車到學校五分鐘，走路大概十五分鐘，附近有傳統市場跟超商。",
            "pests": "透天一樓偶爾會有蟑螂、螞蟻，我每三個月請人來噴一次藥。",
            "heater": "熱水器是瓦斯的，裝在三樓後面陽台外牆上（室外），瓦斯費包在房租裡。",
            "fire": "每層樓梯口有滅火器，每間房有住警器；透天只有一座樓梯，逃生就走樓梯下樓，樓梯不能堆東西。",
        },
    },
    "rooftop": {
        "name": "頂樓加蓋雅房",
        "kind": "雅房",
        "rents": {"low": 4300, "fair": 5500, "high": 7500},
        # 頂加上面沒有住戶（沒有「樓上管線漏水」「樓板薄」「樓上情侶」）；鐵皮頂加不會是「水泥隔間、實心門」
        "exclude": {"electricity": [4], "leak": [1], "noise": [2, 3], "neighbors": [1]},
        "details": {
            "building": "這是五層樓公寓的頂樓加蓋，鐵皮屋頂，要走樓梯上五樓再上去，沒有電梯。"
                        "頂加是很早以前蓋的，沒有建照、使用執照，嚴格講算違建；不過這附近很多都這樣，這麼多年也沒人來拆。",
            "room": "房間大概四坪，有對外窗；屋頂是鐵皮，夏天下午會比較熱。",
            "bathroom": "頂加裡兩間房共用一套衛浴；浴室有一扇小窗，沒有抽風機。打掃是房客輪流，我每個月會上來看一次。",
            "laundry": "樓梯口有一台共用洗衣機，不用錢，衣服直接晾在頂樓平台上，太陽很好。",
            "neighbors": "頂加只有兩間房，另一間住的是大四的學生。",
            "pests": "頂樓蚊子比較多，夏天要記得關紗窗；我每半年請人消毒一次。",
            "subsidy": "頂加的沒辦法報租屋補助啦，戶籍也不能遷進來。",
            "security": "樓下大門跟頂加的門各一把鑰匙，房門也有鎖。"
                        "要換房門鎖可以，自己出錢，退租時換回原本的鎖。",
            "heater": "熱水器是瓦斯的，裝在頂樓平台上（室外），瓦斯費包在房租裡。",
            "fire": "頂加門口有一支滅火器，每間房有住警器；逃生只能走原本那座樓梯往下，頂樓通樓梯的門平常不上鎖。",
        },
    },
    "first_floor_suite": {
        "name": "公寓一樓分租套房",
        "kind": "套房",
        "rents": {"low": 4800, "fair": 6800, "high": 8200},
        # 套房沒有室內陽台（沒有「陽台舊瓦斯熱水器」版本）
        "exclude": {"electricity": [4], "repair": [1]},
        "details": {
            "building": "這是五層樓的老公寓，房間在一樓，整層隔成三間分租套房；不是頂樓加蓋。",
            "room": "房間大概五坪，有一扇對外窗，窗戶對後面的防火巷，採光普通。",
            "bathroom": "套房裡有自己的衛浴；浴室沒有窗戶，有裝抽風機。房間跟浴室自己打掃，公共走道我每兩週請人掃一次。",
            "furniture": "房間有床架、床墊、書桌椅、衣櫃、冷氣跟一台小冰箱。",
            "laundry": "一樓樓梯間旁邊有一台投幣洗衣機，洗一次 20 元，沒有烘衣機；衣服可以晾在後面的曬衣架。",
            "water": "水費每個月固定 100 元；走道有一台飲水機，我每季換濾心；水壓正常，洗澡沒問題。",
            "cooking": "房間裡不能開伙，電磁爐、電鍋都不行；快煮壺、微波爐可以自己放房間用。",
            "neighbors": "這層三間套房，住兩個學生跟一個上班族。",
            "pests": "一樓難免比較會有蟑螂，排水孔記得蓋好；我每三個月請人來消毒一次。",
            "security": "一樓大門跟房門各一把鑰匙，大門口有監視器，窗戶有裝鐵窗。"
                        "要換房門鎖可以，自己出錢，退租時換回原本的鎖。",
            "heater": "熱水器是瓦斯的，裝在後面防火巷的牆上（室外），三間套房共用，瓦斯費包在房租裡。",
            "fire": "走道有滅火器，每間房有住警器；大門就在走道旁邊，失火直接從大門出去，鐵窗沒有逃生口。",
        },
    },
    # 家庭式：一整層三房兩廳兩衛整層出租，玩家和兩位朋友一起租（2026-12-09 使用者決定：家庭式通常整層出租給一起找房的人）
    "family_flat": {
        "name": "家庭式三房兩廳整層出租",
        "kind": "整層住家",
        "rents": {"low": 12000, "fair": 15000, "high": 19500},
        # 熱水器畫在開放式後陽台（每一局都一樣），不會是「室內陽台舊瓦斯熱水器」版本；
        # 整層出租沒有其他房客，排除「隔壁房的學生」「隔壁房客上大夜班」兩個同住房客版本
        # 水電由房客直接繳台電、台水（2026-12-09 使用者決定）：只會是「台電台水自繳」版本
        "exclude": {"repair": [1], "neighbors": [0, 2], "electricity": [0, 1, 2, 3]},
        "details": {
            "building": "這是五層樓的老公寓，三樓一整層三房兩廳兩衛整層出租，適合三個人一起租；沒有電梯，不是頂樓加蓋。",
            "room": "主臥大概六坪、有自己的衛浴，另外兩間各四坪半，每間都有對外窗，採光不錯。",
            "bathroom": "兩套衛浴，一套在主臥裡面，另外兩間房共用一套；浴室有一扇小窗，也有抽風機。整層你們自己打掃。",
            "furniture": "每間房有床架、床墊、書桌椅、衣櫃跟冷氣；客廳有沙發、餐桌，廚房有一台大冰箱。",
            "laundry": "後陽台有一台洗衣機，衣服晾在後陽台；沒有烘衣機。",
            "water": "水費是台水的帳單直接寄來，你們自己繳；客廳有一台飲水機，濾心有貼更換紀錄；水壓正常。",
            "cooking": "可以開伙，廚房有瓦斯爐、抽油煙機跟冰箱；瓦斯費照帳單你們自己分。",
            "fees": "每個月就是房租；電費、水費是台電、台水的帳單直接寄來你們自己繳，瓦斯費也照帳單，網路包在房租裡，沒有管理費。",
            "heater": "熱水器是瓦斯的，裝在後陽台（開放式，室外），瓦斯費照帳單算。",
            "neighbors": "整層只有你們三個；同棟其他戶多是住很久的家庭。",
            "trash": "垃圾跟廚餘要自己拿下去追垃圾車，晚上七點半左右會到巷口；資源回收可以先放後陽台的回收籃。",
            "fire": "樓梯口有滅火器，每間房跟廚房都有住警器；逃生就走樓梯下樓，樓梯間不能堆東西。",
            "location": "走路到學校大概十二分鐘，巷口有超商，附近有傳統市場，買菜回來煮很方便。",
        },
    },
}

# 物件卡的公開資訊（可以送到瀏覽器）：只寫房東本來就會說的事，與上面 details／property_details 一致；
# 不寫任何風險版本、真相或房東個性。地點只寫到區域等級，不寫真實門牌。
_AREA = "臺南市東區・成大周邊"
LISTINGS = {
    "old_apartment": {"title": "近成大｜老公寓採光雅房", "size": "約 4 坪", "floor": "4F／5F",
                      "type": "公寓", "includes": ["網路"], "extras": ["電費另計", "水費每月 100 元"],
                      "tags": ["步行到學校約 10 分鐘", "家具齊全", "共用衛浴"],
                      "equipment": ["床", "書桌椅", "衣櫃", "冷氣", "對外窗"],},
    "elevator": {"title": "電梯大樓｜管理員門禁雅房", "size": "約 5 坪", "floor": "8F",
                 "type": "電梯大樓", "includes": ["網路", "管理費"], "extras": ["電費另計", "水費每月 100 元"],
                 "tags": ["電梯", "管理員", "搭公車到學校約 15 分鐘"],
                 "equipment": ["床", "書桌椅", "衣櫃", "冷氣", "對外窗"],},
    "townhouse": {"title": "透天分租｜平價雅房", "size": "約 4 坪", "floor": "3F／4F",
                  "type": "透天厝", "includes": ["網路"], "extras": ["電費另計", "水費每月 100 元"],
                  "tags": ["步行到學校約 15 分鐘", "騎樓可停機車", "洗衣機免費"],
                  "equipment": ["床", "書桌椅", "衣櫃", "冷氣", "對外窗"],},
    "rooftop": {"title": "頂樓加蓋｜超值雅房", "size": "約 4 坪", "floor": "頂樓加蓋（5F 之上）",
                "type": "頂樓加蓋", "includes": ["網路"], "extras": ["電費另計", "水費每月 100 元"],
                "tags": ["步行到學校約 10 分鐘", "洗衣機免費", "頂樓曬衣"],
                "equipment": ["床", "書桌椅", "衣櫃", "冷氣", "對外窗"],},
    "first_floor_suite": {"title": "一樓分租套房｜獨立衛浴", "size": "約 5 坪", "floor": "1F／5F",
                          "type": "公寓", "includes": ["網路"], "extras": ["電費另計", "水費每月 100 元"],
                          "tags": ["獨立衛浴", "步行到學校約 10 分鐘", "附小冰箱"],
                          "equipment": ["床", "書桌椅", "衣櫃", "冷氣", "小冰箱", "對外窗"]},
    "family_flat": {"title": "家庭式三房兩廳｜整層出租可開伙", "size": "約 28 坪（三房兩廳兩衛）", "floor": "3F／5F",
                    "type": "公寓", "includes": ["網路"], "extras": ["台電帳單自繳", "台水帳單自繳", "瓦斯費照帳單"],
                    "tags": ["整層出租", "三房兩廳兩衛", "適合三人合租", "可開伙"],
                    "equipment": ["床", "書桌椅", "衣櫃", "冷氣", "對外窗"]},
}

# 現場看屋的場景設定（見 docs/設計說明.md §5.4）。只放「這棟建物每一局都一樣」的東西：
# 房間的家具由物件卡的 equipment 產生（同一份資料），隔間材質、設備新舊、電表、熱水器位置這些會隨風險版本改變，
# 一律不畫在背景，交給之後的狀態圖層。街景依周邊環境版本（RISK_VARIANTS["surroundings"] 的 street），只留在後端。
EQUIPMENT_ITEMS = {"床": "bed", "書桌椅": "desk", "衣櫃": "wardrobe", "冷氣": "ac", "小冰箱": "fridge", "對外窗": "window"}
SCENES = {
    "old_apartment": {"room": {"template": "old_apartment_room", "floor": "tile", "window": "iron_bars",
                               "view": "alley_houses", "ac": "window_type", "ceiling": "flat"},
                      "bathroom": {"type": "shared_old", "window": True, "fan": True}, "common": "apartment_stairs"},
    "elevator": {"room": {"template": "elevator_room", "floor": "laminate", "window": "large_curtain",
                          "view": "city_high", "ac": "split", "ceiling": "flat"},
                 "bathroom": {"type": "shared_old", "window": True, "fan": True}, "common": "elevator_hall"},
    "townhouse": {"room": {"template": "old_apartment_room", "floor": "terrazzo", "window": "plain",
                           "view": "townhouse_roofs", "ac": "window_type", "ceiling": "flat"},
                  "bathroom": {"type": "shared_old", "window": False, "fan": True}, "common": "townhouse_stairs"},
    "rooftop": {"room": {"template": "rooftop_room", "floor": "tile", "window": "small",
                         "view": "rooftops_sky", "ac": "split", "ceiling": "metal_slope"},
                "bathroom": {"type": "rooftop", "window": True, "fan": False}, "common": "apartment_stairs"},
    "first_floor_suite": {"room": {"template": "old_apartment_room", "floor": "tile", "window": "iron_bars",
                                   "view": "fire_lane", "ac": "split", "ceiling": "flat", "door": "bathroom"},
                          "bathroom": {"type": "suite_small", "window": False, "fan": True}, "common": "apartment_stairs"},
    # kitchen：家庭式才有的「客廳廚房」場景（洗衣機、熱水器在後陽台，飲水機在客廳）
    "family_flat": {"room": {"template": "old_apartment_room", "floor": "laminate", "window": "plain",
                             "view": "alley_houses", "ac": "split", "ceiling": "flat"},
                    "bathroom": {"type": "shared_old", "window": True, "fan": True}, "common": "apartment_stairs",
                    "kitchen": "family_kitchen"},
}
SCENE_TABS = [("room", "房間"), ("bathroom", "浴室"), ("common", "公共區"), ("street", "樓下與巷口")]
KITCHEN_TAB = ("kitchen", "客廳廚房")      # 只有有 kitchen 場景的建物才有，放在浴室後面


def scene_tabs(building_key):
    """這棟建物的看屋分頁：[(id, 名稱)]。"""
    tabs = list(SCENE_TABS)
    if SCENES[building_key].get("kitchen"):
        tabs.insert(2, KITCHEN_TAB)
    return tabs

# 結算報告附的相關規定（page＝knowledge/wiki 的頁面代號；note 只寫該頁原文有的內容，保留適用前提）
_W_ELEC_RATE = {"page": "rent-and-fees",
                "note": "契約約定電費由房客負擔、以用電度數計費時，每度電費不得超過該租屋電費單的當期每度平均電價"
                        "（應記載事項 壹-六(三)）。"}
_W_ELEC_PUBLIC = {"page": "rent-and-fees",
                  "note": "電費單沒有包含公共設施電費時，房東要先向台電申辦公共設施電費分攤，才能據以向房客收取"
                          "（契約書範本 簽約注意事項八(四)）。"}
_W_ELEC_INFO = {"page": "move-in-day",
                "note": "約定電費由房客負擔時，出租人應提供電費資訊（應記載事項 壹-十一）。"}
_W_LEAK = {"page": "before-signing-checklist",
           "note": "簽約時可以用「現況確認書」（契約書範本附件一）和房東確認有沒有滲漏水，以及處理方式。"}
_W_DEPOSIT = {"page": "deposit",
              "note": "押金最多 2 個月租金；應記載事項列出可從押金抵充的情形：房客毀損房屋的賠償、未先期通知而任意終止的違約金、"
                      "租約消滅後未返還房屋的相當月租金與違約金及未繳清的租金費用、遺留物處理費用（壹-五）。"}
_W_RECEIPT = {"page": "deposit",
              "note": "房客支付押金或租金時，房東應簽寫收據，或在房客持有的契約書上註明收訖；轉帳要保留轉帳收據"
                      "（契約書範本 簽約注意事項七(三)）。"}
_W_EARLY = {"page": "early-termination",
            "note": "契約約定可以提前終止時，一方沒有先期通知就終止，違約金最高不超過一個月租金（應記載事項 壹-十四）；"
                    "沒有可終止的情形時，範本注意事項說明雙方可依契約自由約定違約金（注意事項十二(三)）。"}
_W_REVIEW = {"page": "contract-review-period",
             "note": "契約審閱期至少 3 日，契約不得記載拋棄審閱期間（應記載事項 壹-一、貳-一）。"}
_W_RAISE = {"page": "rent-and-fees",
            "note": "出租人於租賃期間不得藉任何理由要求調漲租金（應記載事項 壹-四）。"}
_W_RETURN = {"page": "prohibited-terms",
             "note": "契約不得記載「承租人須繳回契約書」（應記載事項 貳）。"}
_W_AD = {"page": "prohibited-terms",
         "note": "契約不得記載「廣告僅供參考」（應記載事項 貳-二）；範本注意事項說明簽了這類條款，該條款無效（注意事項二十二）。"}
_W_REPAIR = {"page": "repair-responsibility",
             "note": "租屋或附屬設備損壞原則上由房東修繕，但雙方另有約定、習慣或可歸責於房客的不在此限（應記載事項 壹-九）；"
                     "由房客負責修繕的項目，房東要在簽約前說明並經房客確認，沒有約明確認的由房東修（壹-十一）。"}
_W_HABITABLE = {"page": "repair-responsibility",
                "note": "房東應交付合於居住使用的房屋，並在租期內保持可居住狀態；簽約前要說明房東負責修繕的項目與範圍，"
                        "並提供聯絡方式（租賃條例 第 8 條）。"}

RISK_VARIANTS = {
    "electricity": [
        {"kind": "risk",
         "truth": "房間門口有獨立分電表，但每度收 6 元；房東說不出 6 元是怎麼算出來的，也拿不出台電帳單給租客對照。",
         "reply": "每間都有自己的分電表啦，用多少算多少，一度六塊，附近都差不多這個價。",
         "followup": "六塊就是含公共用電那些啦，台電帳單是整棟的總表，給你看你也對不起來。",
         "wiki": [_W_ELEC_RATE]},
        {"kind": "risk",
         "truth": "房間有分電表，一度 5 元，但每個月另外收 300 元「公共電費」；房東說是走廊燈和飲水機的電，"
                  "但說不出 300 元怎麼算出來的。",
         "reply": "有分電表，一度五塊，算很便宜了啦。",
         "followup": "喔另外每個月有 300 塊公共電費啦，走廊電燈、飲水機那些都要電啊。",
         "wiki": [_W_ELEC_PUBLIC]},
        {"kind": "ok",
         "truth": "房間有分電表，每度依台電帳單的平均單價計算，房東每期會把台電帳單拍照給房客對照。",
         "reply": "有分電表，照台電帳單的單價算，每期帳單我都會拍給你們看。",
         "followup": "對，帳單我都有留，之前的也可以給你看。"},
        {"kind": "risk",
         "truth": "分電表裝在一樓房東上鎖的箱子裡，房東每兩個月自己抄表、傳一個金額給房客；房客看不到度數，也看不到台電帳單。",
         "reply": "有分電表啊，我每兩個月抄一次，再把金額傳給你。",
         "followup": "電表在一樓的箱子裡，有上鎖啦，我抄就好，你不用自己去看。",
         "wiki": [_W_ELEC_RATE, _W_ELEC_INFO]},
        # 整層出租（家庭式）專用：水電帳單由房客直接繳給台電、台水（2026-12-09 使用者決定）；其他建物排除
        {"kind": "ok",
         "truth": "整層有自己的台電電表與台水水表，帳單直接寄到這一戶、由房客自己繳；各房間另裝分電表，方便室友照度數分攤，房東不經手水電費。",
         "reply": "水電都是台電、台水的帳單直接寄給你們，你們自己繳，我不經手。每間房也有分電表，你們室友好分。",
         "followup": "真的啦，帳單寄到這裡，用多少繳多少；房間的分電表是給你們自己對帳用的。"},
    ],
    "leak": [
        {"kind": "risk",
         "truth": "下大雨時窗框會滲水，房間偏潮濕；房東沒有真正修過，只是擦乾。",
         "reply": "以前下大雨有一點潮濕啦，但最近看起來都很正常。",
         "followup": "好啦，下大雨的時候窗框會滲一點水，擦一擦就好，不影響住。",
         "wiki": [_W_LEAK]},
        {"kind": "risk",
         "truth": "浴室天花板有一塊水漬，是樓上管線漏水造成；房東說已經修好了，但拿不出修繕紀錄，也不確定會不會再漏。",
         "reply": "浴室那個是以前的痕跡啦，早就沒事了。",
         "followup": "之前樓上水管漏過，有找人修了啦，單據我可能找不到了。",
         "wiki": [_W_LEAK]},
        {"kind": "ok",
         "truth": "去年外牆做過防水，目前沒有漏水，房東有施工收據。",
         "reply": "去年整棟外牆才做過防水，現在都很乾。",
         "followup": "防水是去年做的，收據我都有留，要看可以給你看。"},
        {"kind": "risk",
         "truth": "房間靠外牆的牆角有壁癌，房東看屋前重新油漆蓋過去，現在看起來很新，但過幾個月通常又會冒出來。",
         "reply": "牆壁上個月才重新油漆過，很乾淨吧。",
         "followup": "那個牆角以前是有一點壁癌啦，油漆補過了，應該還好。",
         "wiki": [_W_LEAK]},
    ],
    # 房屋隔音：只管房屋本身（隔間材質、房門門縫、樓板）；外面的聲音屬於周邊環境，隔壁住的人屬於鄰居
    "noise": [
        {"kind": "risk",
         "truth": "房間是木板隔間，隔壁講話、走動、手機鈴聲都聽得到。",
         "reply": "隔間是有做過的啦，平常還好。",
         "followup": "隔間是木板啦，隔壁講話是聽得到一點，戴耳塞就好了。"},
        {"kind": "risk",
         "truth": "房門是空心的薄木門，門下有一指寬的縫，走廊有人走動、講話和浴室吹風機的聲音都很清楚。",
         "reply": "門就一般的門啦，關起來就好。",
         "followup": "門是比較薄，下面有一點縫啦，你可以自己貼個隔音條。"},
        {"kind": "ok",
         "truth": "房間是水泥隔間、實心房門，關上門後幾乎聽不到隔壁和走廊的聲音。",
         "reply": "這是水泥牆，門也是實心的，關起來很安靜。",
         "followup": "真的很安靜啦，不放心你可以把門關起來聽聽看。"},
        {"kind": "risk",
         "truth": "樓板很薄，樓上走路、拖椅子和半夜洗澡的水聲在房間裡都聽得到。",
         "reply": "老房子偶爾有一點聲音，很正常啦。",
         "followup": "樓板是比較薄一點，樓上走路、拖椅子會聽到，大家都會互相注意啦。"},
    ],
    # 周邊環境：建物外面的店家、交通、設施（V0.6 新增）
    "surroundings": [
        {"kind": "risk", "street": "street_railway",
         "truth": "房子離鐵路平交道大約 50 公尺，平交道警示鈴和火車經過的聲音很明顯，深夜也有班次。",
         "reply": "這裡交通很方便啦，去哪裡都近。",
         "followup": "附近是有平交道啦，火車經過會有聲音，住久了就習慣了。"},
        {"kind": "risk", "street": "street_breakfast",
         "truth": "隔壁一樓是早餐店，清晨四、五點就開始備料，油煙會往樓上飄；樓梯間和廚房常看到蟑螂。",
         "reply": "隔壁就是早餐店，起床就有早餐吃，超方便。",
         "followup": "早上是會有一點煎台的油煙味啦；蟑螂老房子難免，我會請人來噴藥。",
         "details": {"pests": "蚊子還好；蟲的話我每三個月會請人來噴一次藥。"}},
        {"kind": "risk", "street": "street_night_market",
         "truth": "巷口有一間熱炒店營業到半夜，晚上到十二點多都有客人聊天、划拳的聲音，週末更吵；"
                  "巷子裡垃圾多，晚上會看到老鼠。白天看屋完全感覺不出來。",
         "reply": "白天你也聽到了，很安靜吧，附近生活機能超好。",
         "followup": "巷口有間熱炒店啦，晚上是比較熱鬧一點，十二點多就收了；垃圾是有點多，偶爾會看到老鼠。",
         "details": {"pests": "蚊子還好；我每三個月會請人來消毒一次。"}},
        {"kind": "risk", "street": "street_temple",
         "truth": "巷口有一間宮廟，平常很安靜，但節慶和神明生日時有鞭炮、陣頭，香火味會飄進房間，一年有好幾次。",
         "reply": "附近有間小廟啦，平常很安靜。",
         "followup": "廟遇到節慶、神明生日會放鞭炮、有陣頭，香也會飄過來一點，一年是有幾次啦。"},
        {"kind": "risk", "street": "street_construction",
         "truth": "對面在蓋大樓，平日早上八點到下午五點有打樁和機具噪音、灰塵很多，工地預計還要一年才完工。",
         "reply": "對面在施工而已，快蓋好了啦。",
         "followup": "工地是平日白天會吵，灰塵也比較多，聽說還要一年左右才蓋好。"},
        {"kind": "risk", "street": "street_main_road",
         "truth": "房間窗戶面向大馬路，晚上到半夜車聲、機車聲很明顯；窗戶是一般窗，不是氣密窗。",
         "reply": "外面是馬路啦，交通很方便，關窗就還好。",
         "followup": "晚上車是比較多一點，窗戶不是氣密窗，怕吵可以戴耳塞。"},
        {"kind": "ok", "street": "street_quiet",
         "truth": "房子在住宅區巷子裡，附近沒有夜間營業的店家、工地或鐵路，白天晚上都很安靜。",
         "reply": "這邊是住宅區，附近都是住家，很安靜。",
         "followup": "附近真的都是住家，不放心你可以晚上再來附近走走看。"},
    ],
    # 鄰居與同住房客：同層／同棟住戶的作息與習慣（V0.6 新增）
    "neighbors": [
        {"kind": "risk",
         "truth": "隔壁房的學生傍晚下課後到半夜常在房間彈吉他、唱歌。",
         "reply": "隔壁都是學生，很單純啦。",
         "followup": "隔壁是有個學生會彈吉他，晚上有時候會唱一下，你跟他講就好。"},
        {"kind": "risk",
         "truth": "樓上住了一對情侶，常常從晚上吵到半夜，大聲吵架、摔東西。",
         "reply": "樓上是一對年輕人啦，人都很好。",
         "followup": "偶爾會吵架啦，年輕人嘛，吵完就好了。"},
        {"kind": "risk",
         "truth": "隔壁房客在超商上大夜班，早上八、九點下班回來洗澡、關門都很大聲，白天在睡覺時也很怕吵。",
         "reply": "隔壁那個很安靜啊，白天都在睡覺。",
         "followup": "他是上大夜班啦，早上下班回來可能會有一點洗澡、關門的聲音。"},
        {"kind": "risk",
         "truth": "合約寫禁養寵物，但同層有房客偷養一隻狗，白天主人不在時會一直叫，走廊有狗毛和尿味。",
         "reply": "合約有寫不能養寵物啦，我會盯著。",
         "followup": "好啦，同層是有人偷養一隻小狗，我有在跟他講了。"},
        {"kind": "ok",
         "truth": "同層房客作息正常；同棟其他住戶多是住很久的長輩，早睡、會互相照應，晚上很安靜。",
         "reply": "這邊住的人都很單純，大家作息都很正常。",
         "followup": "真的啦，同棟都是住很久的老鄰居，晚上很安靜，你可以晚上來看看。"},
    ],
    "deposit": [
        {"kind": "risk",
         "truth": "押金兩個月；退租時會扣清潔費，但金額和扣款標準沒有事先寫清楚。",
         "reply": "押金兩個月，退租看房間狀況。清潔費到時候再說。",
         "followup": "退租的時候要扣清潔費啦，多少看情況，我不會亂扣的。",
         "wiki": [_W_DEPOSIT]},
        {"kind": "risk",
         "truth": "押金兩個月，但房東規定未住滿一年押金不退，而且退租時一律扣 1,500 元冷氣清洗費。",
         "reply": "押金兩個月，住滿就會退啦。",
         "followup": "沒住滿一年押金就不退喔，退租還要扣冷氣清洗費一千五，這很正常。",
         "wiki": [_W_DEPOSIT, _W_EARLY]},
        {"kind": "ok",
         "truth": "押金兩個月；退租點交後一週內全額退還，可扣款的項目（例如人為損壞）都寫在合約裡。",
         "reply": "押金兩個月，退租點交完一個禮拜內退，可以扣什麼合約都有寫。",
         "followup": "對，可以扣的項目都寫在合約裡，沒寫的我不會扣。"},
        {"kind": "risk",
         "truth": "押金兩個月要付現金，房東不開收據，也不肯在合約上註明已收到押金。",
         "reply": "押金兩個月，付現金比較方便啦。",
         "followup": "收據喔？我們都講信用的啦，合約上寫押金兩個月就好，不用另外簽收。",
         "wiki": [_W_RECEIPT]},
    ],
    "contract": [
        {"kind": "risk",
         "truth": "房東希望租客先付訂金再看完整合約；合約寫著提前解約押金不退。",
         "reply": "合約我有準備，先付訂金之後再慢慢看也行啦。",
         "followup": "合約就是一般的啦，提前解約押金不退，這很正常吧。",
         "wiki": [_W_REVIEW, _W_EARLY]},
        {"kind": "risk",
         "truth": "合約是房東自己寫的，裡面有「房東可視情況調漲租金」的條款，而且簽完不給租客副本。",
         "reply": "合約我自己有寫一份，很簡單啦，就一般的東西。",
         "followup": "裡面是有寫房租可能會調啦，物價一直漲嘛；合約我收著就好，你不用帶回去。",
         "wiki": [_W_RAISE, _W_RETURN]},
        {"kind": "ok",
         "truth": "房東使用內政部的住宅租賃定型化契約範本，願意讓租客先帶回去看，簽約後雙方各一份。",
         "reply": "合約是用內政部的範本，你可以先帶回去看，沒問題再簽。",
         "followup": "簽完我們一人一份，有什麼看不懂的條款都可以問我。"},
        {"kind": "risk",
         "truth": "合約裡寫著「廣告內容僅供參考」，房東說這是他的標準版本、不能改；網路上的照片和實際房間有落差。",
         "reply": "合約就是我的標準版本，大家都簽一樣的。",
         "followup": "裡面是有寫廣告僅供參考啦，網路照片拍得比較漂亮嘛，這很正常。",
         "wiki": [_W_AD]},
    ],
    "repair": [
        {"kind": "risk",
         "truth": "冷氣已經用了好幾年，熱水器目前能用；設備壞了的修理費由誰負擔沒有講清楚，房東傾向要租客分攤。",
         "reply": "冷氣和熱水器都能用，若壞了再看是誰弄壞的囉。",
         "followup": "冷氣用好幾年了，要是壞了修理費我們再看看怎麼分。",
         "wiki": [_W_REPAIR]},
        {"kind": "risk",
         "truth": "熱水器是裝在室內陽台的舊瓦斯熱水器，用了十幾年，陽台通風不太好；房東說還能用就不想換。",
         "reply": "熱水器是瓦斯的，熱水很夠，很好用。",
         "followup": "用十幾年了啦，但都沒壞過，陽台窗戶打開就通風了。",
         "wiki": [_W_HABITABLE],
         # 房東會直接講的表面事實（不含老舊、通風差）
         "details": {"heater": "熱水器是瓦斯的，裝在後面的室內陽台，瓦斯費包在房租裡。"}},
        {"kind": "ok",
         "truth": "冷氣和熱水器都是兩年內換新的；非人為損壞由房東負責修理，通常三天內處理。",
         "reply": "冷氣熱水器都是前兩年換新的，壞了我負責修。",
         "followup": "只要不是人為弄壞的，修理費我出，通常三天內會找人來。"},
        {"kind": "risk",
         "truth": "合約寫著「房屋內設備損壞一律由房客負責修理」，連用了很多年的冷氣老化壞掉也算在內。",
         "reply": "設備都好好的啦，用的人自己要愛惜就好。",
         "followup": "合約是有寫設備壞了房客自己修啦，你用的你負責，很合理吧。",
         "wiki": [_W_REPAIR]},
    ],
}

CLASSIC = {
    "persona": "pushy",
    "building": "old_apartment",
    "price": "high",          # 老公寓偏高價位 7,500（與 V0.5 起的經典情境相同）
    "risks": {key: 0 for key in RISK_VARIANTS},
    # 看屋時段（kind 定義見 viewing.SLOT_KINDS）：平日傍晚、早上、平日白天下雨
    "slots": [
        {"kind": "weekday_evening", "day": "週三", "time": "傍晚 6:30", "weather": "sunny"},
        {"kind": "morning", "day": "週六", "time": "早上 9:00", "weather": "sunny"},
        {"kind": "weekday_day", "day": "週四", "time": "下午 3:00", "weather": "rain"},
    ],
}


# 示範模式（拍期末影片用，V0.6 階段 8）：每次都是同一間、同一組問題，可以重拍
# 老公寓四樓雅房＋樓下早餐店＋隔壁愛唱歌的學生＋下雨窗框滲水＋押金扣款沒寫清楚；其他四類沒問題
DEMO = {
    "persona": "pushy",
    "building": "old_apartment",
    "price": "fair",          # 5,800，行情內
    "risks": {"electricity": 2, "leak": 0, "noise": 2, "surroundings": 1,
              "neighbors": 0, "deposit": 0, "contract": 2, "repair": 2},
    # 三個時段各看得到不同的問題：傍晚聽到唱歌、早上聞到早餐店油煙、下雨天看到窗框滲水
    "slots": [
        {"kind": "weekday_evening", "day": "週三", "time": "晚上 7:00", "weather": "sunny"},
        {"kind": "morning", "day": "週六", "time": "早上 9:00", "weather": "sunny"},
        {"kind": "weekday_day", "day": "週四", "time": "下午 3:00", "weather": "rain"},
    ],
}
DEMO_SEED = 20261209   # 示範模式婉拒後看的下一間：用固定 seed，每次也一樣

def allowed_variants(building_key, risk_key):
    """這種建物可以出現的風險版本 index。"""
    excluded = BUILDINGS[building_key].get("exclude", {}).get(risk_key, [])
    return [i for i in range(len(RISK_VARIANTS[risk_key])) if i not in excluded]


def _pick_variant(rng, building_key, risk_key, ok_chance=OK_CHANCE):
    allowed = allowed_variants(building_key, risk_key)
    ok = [i for i in allowed if RISK_VARIANTS[risk_key][i]["kind"] == "ok"]
    risky = [i for i in allowed if RISK_VARIANTS[risk_key][i]["kind"] == "risk"]
    if ok and (not risky or rng.random() < ok_chance):
        return rng.choice(ok)
    return rng.choice(risky)


def random_scenario(rng=None):
    """隨機抽一組情境；至少 MIN_RISKY 項風險是真的有問題。rng 可傳 random.Random(seed) 以便重現。

    先抽房東、建物與月租價位，再依建物抽各項風險版本（排除和建物矛盾的版本）；
    價位偏低時，周邊環境與鄰居比較容易抽到有問題的版本。
    """
    rng = rng or random.Random()
    persona = rng.choice(sorted(PERSONAS))
    building = rng.choice(sorted(BUILDINGS))
    price = rng.choice(PRICE_TIERS)

    def ok_chance(key):
        return 1 - CHEAP_RISK_CHANCE if price == "low" and key in CHEAP_SUSPECT_KEYS else OK_CHANCE

    while True:
        risks = {key: _pick_variant(rng, building, key, ok_chance(key)) for key in RISK_VARIANTS}
        risky = sum(RISK_VARIANTS[k][i]["kind"] == "risk" for k, i in risks.items())
        if risky >= MIN_RISKY:
            break
    return {"persona": persona, "building": building, "price": price, "risks": risks}


def scenario_of(state):
    """取出 state 的情境；舊版 state 沒有情境時視為經典情境。"""
    return (state or {}).get("scenario") or CLASSIC


def risk_variant(state, key):
    return RISK_VARIANTS[key][scenario_of(state)["risks"][key]]


def persona_of(state):
    return PERSONAS[scenario_of(state)["persona"]]


def building_of(state):
    return BUILDINGS[scenario_of(state)["building"]]


def price_of(state):
    """這一局的月租價位：low／fair／high（舊版 state 沒有記錄時當作 fair）。"""
    return scenario_of(state).get("price", "fair")


def rent_of(state):
    return building_of(state)["rents"][price_of(state)]


def rent_text(state):
    return f"{rent_of(state):,}"


def property_info(state):
    """公開房屋資訊（可以顯示給玩家）。"""
    return f"{building_of(state)['name']}，月租 {rent_text(state)} 元，押金兩個月。"


def listing_info(state):
    """物件卡的公開資訊（白名單欄位，可以送到瀏覽器）。"""
    building = building_of(state)
    listing = LISTINGS[scenario_of(state)["building"]]
    return {
        "title": listing["title"],
        "name": building["name"],
        "kind": building["kind"],
        "rent": rent_of(state),
        "deposit": "兩個月",
        "size": listing["size"],
        "floor": listing["floor"],
        "type": listing["type"],
        "area": _AREA,
        "includes": list(listing["includes"]),
        "extras": list(listing["extras"]),
        "tags": list(listing["tags"]),
        "equipment": list(listing["equipment"]),
    }


def scene_of(state):
    """這一間的完整場景設定（後端用；street 依周邊環境版本，不可直接送到瀏覽器）。"""
    building_key = scenario_of(state)["building"]
    scene = SCENES[building_key]
    room = {**scene["room"], "items": [EQUIPMENT_ITEMS[e] for e in LISTINGS[building_key]["equipment"]]}
    out = {"room": room, "bathroom": scene["bathroom"], "common": scene["common"],
           "street": risk_variant(state, "surroundings")["street"]}
    if scene.get("kitchen"):
        out["kitchen"] = scene["kitchen"]
    return out


def scene_public(state):
    """一開始就可以送到瀏覽器的場景設定（只依建物而變；不含街景）。"""
    scene = scene_of(state)
    return {key: value for key, value in scene.items() if key != "street"}


def opening_line(state):
    return persona_of(state)["opening"].format(rent=rent_text(state), kind=building_of(state)["kind"])
