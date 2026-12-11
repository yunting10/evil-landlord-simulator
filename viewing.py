"""現場看屋（V0.6 階段 3）：看屋時段、時間預算、觀察動作、線索表。純資料＋純函式，不依賴介面。

流程（state["phase"]）：listing（看物件＋訊息詢問）→ scheduling（選時段）→ viewing（現場，計時）
→ deciding（決定租或婉拒）→ settled（已結算）。流程控制在 engine.py，這裡只放資料與計算。

- 看屋總時間 20 分鐘，只能看一次；看屋中跟房東講一句話 0.5 分鐘，觀察動作 1～3 分鐘，每個動作只能做一次。
- 線索依「時段＋天氣」決定出不出現；key=True 表示這條線索算「實際確認」到這一類（有問題或確認沒問題）。
- herring=True 是誤導線索：看起來可疑、其實沒事（報告會說明，key 一定是 False）。
- 線索表用真相文字的片段對應到 scenario.RISK_VARIANTS 的版本（不靠 index），測試會確認每個版本都對得到。
此檔內容屬隱藏資訊：只有玩家已經看到的觀察結果文字可以送到瀏覽器（見 public_view）。
"""
import random

from scenario import CLASSIC, RISK_VARIANTS, SCENES, scenario_of, scene_of, scene_tabs
from property_details import detail_answer
from scene_art import STREET_ACTION, TOOL_ACTIONS, anchor_boxes, hotspots, sound_point, window_box

TOTAL_MINUTES = 20
TALK_MINUTES = 0.5

# ---------- 看屋時段 ----------
# kind：weekday_day 平日白天／weekday_evening 平日傍晚／morning 早上／weekend_day 週末白天
# 看屋時間都在 9:00～19:00（2026-12-09 使用者決定：不要太早或太晚）
SLOT_KINDS = {
    "weekday_day": {"days": ["週一", "週二", "週三", "週四", "週五"], "times": ["上午 10:30", "下午 3:00"]},
    "weekday_evening": {"days": ["週一", "週二", "週三", "週四", "週五"], "times": ["傍晚 6:00", "傍晚 6:30", "晚上 7:00"]},
    "morning": {"days": ["週二", "週四", "週六"], "times": ["早上 9:00", "早上 9:30"]},
    "weekend_day": {"days": ["週六", "週日"], "times": ["上午 10:00", "下午 2:00"]},
}
RAIN_CHANCE = 0.3
# 房東個性不方便的時段（忙碌上班族：平日白天要上班）
PERSONA_AVOID = {"busy": ["weekday_day"]}
PERSONA_SLOT_NOTE = {"busy": "平日白天我要上班沒空喔，"}

# 線索的 when：符合其中任一個就出現
#   any 任何時段；dry 沒下雨；rain 下雨；day 白天（平日或週末）；weekday_day；weekend；evening；morning
WHEN_TOKENS = {"any", "dry", "rain", "day", "weekday_day", "weekend", "evening", "morning"}


def slot_matches(when, slot):
    kind, rain = slot["kind"], slot["weather"] == "rain"
    checks = {
        "any": True,
        "dry": not rain,
        "rain": rain,
        "day": kind in ("weekday_day", "weekend_day"),
        "weekday_day": kind == "weekday_day",
        "weekend": kind == "weekend_day",
        "evening": kind == "weekday_evening",
        "morning": kind == "morning",
    }
    return any(checks[token] for token in when)


def slot_label(slot):
    weather = "預報有雨" if slot["weather"] == "rain" else "晴"
    return f"{slot['day']}{slot['time']}（{weather}）"


CLASSIC_SLOTS = CLASSIC["slots"]

# ---------- 觀察動作（共 24 個；area「廚房」的 3 個只有家庭式才有，「看公共洗衣機」家庭式沒有（洗衣機在後陽台）。
# 2026-12-09 使用者要求可互動的東西變多、每個花的時間變少：原本 2～3 分鐘的改成 1～2 分鐘；
# 每一棟可做的動作分鐘合計仍比看屋時間多，一定要取捨） ----------
ACTIONS = {
    "check_walls": {"area": "房間", "label": "看窗框、牆角、天花板", "minutes": 1},
    "knock_wall": {"area": "房間", "label": "敲敲隔間牆、關門聽聲音", "minutes": 1},
    "listen": {"area": "房間", "label": "安靜待一分鐘聽聲音", "minutes": 1},
    "test_ac": {"area": "房間", "label": "試開冷氣", "minutes": 1},
    "open_wardrobe": {"area": "房間", "label": "打開衣櫃看看", "minutes": 1},
    "check_bed": {"area": "房間", "label": "坐坐看床、按按床墊", "minutes": 1},
    "test_signal": {"area": "房間", "label": "用手機測網速、看訊號", "minutes": 1},
    "open_window": {"area": "房間", "label": "打開窗戶看看、聞聞", "minutes": 1},
    "hot_water": {"area": "浴室", "label": "開熱水等一下", "minutes": 1},
    "check_drain": {"area": "浴室", "label": "看排水孔與角落", "minutes": 1},
    "check_water": {"area": "浴室", "label": "開水龍頭、看水壓", "minutes": 1},
    "check_vent": {"area": "浴室", "label": "開抽風機、聞聞味道", "minutes": 1},
    "check_kitchen": {"area": "廚房", "label": "看廚房水槽與櫥櫃", "minutes": 1},
    "check_laundry": {"area": "廚房", "label": "看後陽台的洗衣機、熱水器", "minutes": 1},
    "check_dispenser": {"area": "廚房", "label": "看飲水機濾心紀錄", "minutes": 1},
    "check_meter": {"area": "公共區", "label": "看電表", "minutes": 1},
    "check_hallway": {"area": "公共區", "label": "看走廊、鞋櫃、信箱", "minutes": 1},
    "check_trash": {"area": "公共區", "label": "看垃圾區、樓梯間", "minutes": 1},
    "check_fire": {"area": "公共區", "label": "看消防設備與逃生路線", "minutes": 1},
    "check_washer": {"area": "公共區", "label": "看公共洗衣機", "minutes": 1},
    "walk_around": {"area": "外面", "label": "到樓下和巷口繞一圈", "minutes": 2},
    "check_parking": {"area": "外面", "label": "看機車停車格", "minutes": 1},
    "read_contract": {"area": "文件", "label": "請房東拿合約範本來看", "minutes": 1},
    "electric_bill": {"area": "文件", "label": "請房東拿最近的電費單來看", "minutes": 1},
}

# 沒有任何線索出現時的中性描述
NEUTRAL = {
    "check_walls": "窗框、牆角和天花板看起來都還算正常。",
    "knock_wall": "敲牆、關門聽了一下，沒有特別的感覺。",
    "listen": "安靜待了一分鐘，沒聽到什麼特別的聲音。",
    "test_ac": "冷氣開起來有冷風，運轉正常。",
    "open_wardrobe": "衣櫃打開乾乾淨淨，沒有霉味。",
    "check_bed": "坐上去床墊軟硬適中，看起來還算乾淨。",
    "test_signal": "手機訊號滿格，連房東的網路測了一下，看影片沒問題。",
    "check_water": "水龍頭水壓正常，洗手台排水也很順。",
    "hot_water": "熱水等一下就來了，水溫正常。",
    "check_drain": "排水孔和浴室角落還算乾淨。",
    "check_vent": "浴室通風還可以，聞起來沒有霉味。",
    "open_window": "打開窗戶，空氣還算流通，沒有聞到特別的味道，外面也沒什麼聲音。",
    "check_washer": "洗衣機看起來還算乾淨。",     # 實際文字由 observe_text 依日常資料組合
    "check_parking": "樓下路邊畫了一排白色機車格。",   # 實際文字依浴室有沒有窗戶、抽風機（vent_text）
    "check_kitchen": "流理台和水槽都還算乾淨，水槽下的櫃子乾乾的，沒有異味。",
    "check_laundry": "後陽台有一台直立式洗衣機，熱水器掛在陽台外牆上，陽台是開放的，通風不錯。",
    "check_dispenser": "飲水機側面貼著濾心更換紀錄，上一次是三個月前換的。",
    "check_meter": "看了一下電表的位置，沒有特別的地方。",
    "check_hallway": "走廊、鞋櫃和信箱看起來都很普通。",
    "check_trash": "垃圾區和樓梯間還算整齊。",
    "walk_around": "樓下和巷口繞了一圈，沒看到什麼特別的。",
    "read_contract": "房東拿出合約範本，你翻了一下，沒看到特別的條文。",
    "electric_bill": "房東拿出電費單給你看，沒看到特別的地方。",
}


def _c(action, text, when=("any",), key=True, herring=False, note="", overlay=None, sound=None):
    """overlay：(錨點, 圖層種類)，看到這條線索後在場景上畫的東西（規格 §4；錨點位置在 scene_art.anchor_boxes）。
    sound：(方向, sound_id)，聽到的聲音從哪裡來（規格 §5；方向位置在 scene_art.sound_points）。
    sound_id 保留給之後加真的音效，這一版不送到瀏覽器。"""
    return {"action": action, "when": tuple(when), "text": text, "key": key and not herring,
            "herring": herring, "note": note, "overlay": overlay, "sound": sound}


# ---------- 線索表：{風險 key: [(真相片段, 房東解釋（規則模式）, [線索...]), ...]} ----------
CLUES = {
    "electricity": [
        ("每度收 6 元", "台電帳單是整棟的啦，給你看你也對不起來，6 塊附近都這個價。", [
            _c("check_meter", "房門口有一個獨立分電表，數字看得很清楚。", key=False, overlay=("utility", "sub_meter")),
            _c("electric_bill", "房東翻了一下說帳單沒留，只拿得出自己寫的收費表，上面寫「每度 6 元」，沒有台電帳單可以對照。"),
        ]),
        ("300 元「公共電費」", "走廊燈跟飲水機都要電啊，300 很合理啦。", [
            _c("check_meter", "房門口有獨立分電表；走廊另外有一個總表，旁邊貼著「公共電費每月 300 元」的紙條。", overlay=("utility", "meter_note")),
            _c("electric_bill", "房東拿出台電帳單，是整棟的總帳單，看不出 300 元公共電費是怎麼分出來的。"),
        ]),
        ("依台電帳單的平均單價", "", [
            _c("check_meter", "房門口有獨立分電表，數字清楚。", key=False, overlay=("utility", "sub_meter")),
            _c("electric_bill", "房東拿出上一期的台電帳單和每間的抄表紀錄，每度單價算得出來。"),
        ]),
        ("上鎖的箱子", "表我每兩個月都會抄啦，你相信我就好。", [
            _c("check_meter", "房門口找不到電表；房東說電表都在一樓，打開看是一個上了鎖的鐵箱。", overlay=("utility", "padlock")),
            _c("electric_bill", "房東說帳單都在他那邊，只給你看一張手機截圖：「這期電費 1,280 元」，沒有度數也沒有台電帳單。"),
        ]),
        ("台電電表與台水水表", "", [       # 家庭式整層出租專用
            _c("check_meter", "房門口有獨立分電表；樓梯間的總表區有這一戶自己的台電電表，旁邊貼著門牌號碼。",
               overlay=("utility", "sub_meter")),
            _c("electric_bill", "房東拿出上一期寄到這一戶的台電、台水帳單，地址就是這裡，用多少繳多少。"),
        ]),
    ],
    "leak": [
        ("窗框會滲水", "那是之前颱風啦，擦一擦就好了。", [
            _c("check_walls", "窗框下緣的油漆起泡了一圈，摸起來是乾的。", when=("dry",), overlay=("window_bottom", "water_stain")),
            _c("check_walls", "窗框下緣有新的水痕，牆角摸起來濕濕的。", when=("rain",), overlay=("window_bottom", "wet_stain")),
        ]),
        ("樓上管線漏水", "那是樓上之前水管的問題，已經修好了啦。", [
            _c("check_drain", "抬頭看到浴室天花板有一塊黃褐色的水漬。", overlay=("bath_ceiling", "water_stain")),
            _c("check_vent", "抽風機開著，浴室還是聞得到一股霉味，抽風機格柵周圍的天花板有一圈黑黑的霉點。",
               overlay=("bath_vent", "mold_spots")),
        ]),
        ("外牆做過防水", "", [
            _c("check_walls", "窗框和牆角都很乾淨，摸起來乾燥。"),
            _c("check_drain", "浴室磁磚縫有一點黑黑的，看起來像沒刷乾淨。", herring=True,
               note="磁磚縫的黑色是水垢，屬於清潔問題，不是漏水。", overlay=("drain", "grout_dark")),
            _c("check_water", "洗手台下面的水管表面有點鏽，摸起來是乾的。", herring=True,
               note="舊水管表面生鏽，沒有滴水，不是漏水。"),
        ]),
        ("壁癌", "剛重新油漆過啦，很乾淨吧。", [
            _c("check_walls", "靠外牆的牆角油漆特別新，聞得到油漆味；踢腳板附近有一點白色粉末。", overlay=("wall_corner", "fresh_paint")),
            _c("open_wardrobe", "打開衣櫃，背板靠外牆那面有一片白色粉末，聞得到一點霉味。"),
            _c("check_kitchen", "水槽下的櫃子靠外牆那面也有一片新油漆，邊邊有白色粉末，櫃子裡有點潮。",
               overlay=("kitchen_cabinet", "fresh_paint")),
        ]),
    ],
    "noise": [
        ("木板隔間", "隔間都這樣啦，戴耳塞就好。", [
            _c("knock_wall", "敲隔間牆是空空的「咚咚」聲，像是木板；隔壁有人講電話，聽得一清二楚。"),
        ]),
        ("空心的薄木門", "你自己貼個隔音條就好了。", [
            _c("knock_wall", "房門很輕，是空心的；門下有一指寬的縫，關上門還是聽得到走廊的腳步聲。"),
        ]),
        ("水泥隔間", "", [
            _c("knock_wall", "敲牆是實實的水泥聲，房門很重，關上後幾乎聽不到走廊的聲音。"),
            _c("check_walls", "牆上有幾個舊釘孔和膠帶痕跡。", herring=True,
               note="前房客掛東西留下的釘孔，不影響隔音或屋況。", overlay=("wall_back", "nail_holes")),
            _c("check_bed", "坐上去床架會吱吱響。", herring=True, note="床架鬆了，鎖緊螺絲就好，跟房屋隔音無關。"),
        ]),
        ("樓板很薄", "樓上有人在家啦，偶爾而已。", [
            _c("listen", "樓上傳來走路和拖椅子的聲音，聽得很清楚。", when=("evening", "morning", "weekend"), sound=("ceiling", "footsteps_upstairs")),
            _c("knock_wall", "敲牆是水泥聲，房門也還算厚。", key=False),
        ]),
    ],
    "surroundings": [
        ("鐵路平交道", "交通方便嘛，住久了就習慣。", [
            _c("listen", "遠遠傳來平交道「噹噹噹」的警示鈴，接著一列火車轟隆隆經過，窗戶有點震。", sound=("window", "railway_crossing")),
            _c("walk_around", "走到巷口就看到鐵路平交道，大概五十公尺。"),
            _c("open_window", "打開窗戶，遠處平交道「噹噹噹」的聲音一下子清楚很多。"),
        ]),
        ("早餐店", "老房子難免有蟑螂啦，我會請人來噴藥。", [
            _c("listen", "樓下傳來鐵板鏟子的聲音，一股煎台的油煙味從窗戶飄進來。", when=("morning",), sound=("window", "breakfast_griddle")),
            _c("check_drain", "排水孔旁邊有兩隻蟑螂屍體，角落放著蟑螂餌劑。", overlay=("drain", "cockroach")),
            _c("check_trash", "樓梯間地上有油漬，角落放著蟑螂屋。", overlay=("trash", "cockroach")),
            _c("open_wardrobe", "衣櫃角落有幾顆黑黑的蟑螂屎。", key=False),
            _c("check_kitchen", "流理台角落放著蟑螂屋，水槽下的櫃子裡有幾顆蟑螂屎。", key=False,
               overlay=("kitchen_counter", "cockroach")),
            _c("walk_around", "隔壁一樓是早餐店，招牌寫「營業時間 05:00–11:00」。"),
            _c("open_window", "打開窗戶，飄進來一股煎台的油煙味，窗框摸起來有一層油油的。"),
        ]),
        ("熱炒店", "生活機能好嘛，晚上肚子餓很方便。", [
            _c("listen", "窗外傳來划拳和大聲聊天的聲音，還有炒菜的鍋鏟聲，很熱鬧。", when=("evening",), sound=("window", "night_market")),
            _c("check_trash", "垃圾區堆滿了餐廳的廚餘袋，旁邊有被老鼠咬破的痕跡。", overlay=("trash", "garbage_bags")),
            _c("walk_around", "巷口有一間熱炒店，門口貼著「營業到凌晨 1 點」。"),
            _c("open_window", "打開窗戶，飄進來一股炒菜的油煙和廚餘的味道。"),
        ]),
        ("宮廟", "平常都很安靜啦，一年才幾次。", [
            _c("walk_around", "巷口有一間宮廟，門口貼著下個月的遶境公告，地上還有鞭炮屑。"),
            _c("listen", "很安靜，偶爾聞到一點燒香的味道。", key=False, sound=("window", "quiet_incense")),
            _c("open_window", "打開窗戶，聞得到燒香的味道，窗框上有一層薄薄的香灰。", key=False),
        ]),
        ("蓋大樓", "快蓋好了啦，蓋好附近還會更熱鬧。", [
            _c("listen", "外面一直傳來打樁的「咚、咚」聲和機具的轟轟聲。", when=("weekday_day",), sound=("window", "construction")),
            _c("check_walls", "窗台上有一層灰灰的粉塵，手指一摸就黑了。", overlay=("window_sill", "dust")),
            _c("walk_around", "對面是工地，圍籬上的告示牌寫「預計完工：明年年底」。"),
            _c("open_window", "打開窗戶，粉塵跟著風飄進來，窗框上一層灰白色的灰。"),
        ]),
        ("面向大馬路", "交通很方便啊，關窗就還好。", [
            _c("listen", "窗外車聲不斷，機車呼嘯而過；窗戶是一般的鋁窗，關上還是聽得到。", sound=("window", "traffic")),
            _c("walk_around", "房子就在大馬路邊，車流量很大。"),
            _c("open_window", "打開窗戶，車聲一下子大了很多，機車和公車的引擎聲很清楚。"),
        ]),
        ("住宅區巷子", "", [
            _c("listen", "窗外很安靜，沒有車聲或店家的聲音。", sound=("window", "quiet_street")),
            _c("walk_around", "巷子裡都是住家，附近沒有餐廳、工地或鐵路。"),
            _c("open_window", "打開窗戶，外面很安靜，只聽得到幾聲鳥叫，風吹進來很舒服。"),
            _c("check_trash", "垃圾區有幾袋還沒收的垃圾。", herring=True,
               note="垃圾車來之前暫放、有分類，沒有異味，不是衛生問題。", overlay=("trash", "garbage_bags")),
        ]),
    ],
    "neighbors": [
        ("彈吉他、唱歌", "學生嘛，你跟他講一下他就會小聲了。", [
            _c("listen", "隔壁房傳來吉他聲，有人在唱歌，歌詞都聽得清楚。", when=("evening",), sound=("wall", "neighbor_singing")),
            _c("check_hallway", "隔壁房門口放著一個吉他袋。", key=False, overlay=("hallway", "guitar_case")),
        ]),
        ("情侶", "年輕人偶爾吵架啦，吵完就好了。", [
            _c("listen", "樓上突然傳來兩個人大聲吵架的聲音，接著「碰」一聲，像是東西摔到地上。", when=("evening",), sound=("ceiling", "quarrel_upstairs")),
            _c("check_hallway", "往樓上的樓梯口，有一扇門的門框裂了一道，像是被用力甩過。", overlay=("door", "damaged_doorframe")),
        ]),
        ("大夜班", "他上大夜班啦，人很好，只是作息不一樣。", [
            _c("listen", "走廊傳來很大的關門聲，接著隔壁浴室開始嘩啦啦的洗澡聲。", when=("morning",), sound=("hallway", "door_shower")),
            _c("check_hallway", "鞋櫃上放著超商制服和識別證，門口貼著「白天睡覺，請小聲」。", overlay=("hallway", "uniform_note")),
            _c("check_washer", "洗衣機蓋子上放著一套待洗的超商制服。", key=False),
        ]),
        ("偷養一隻狗", "那個我有在跟他講了啦。", [
            _c("listen", "隔壁傳來狗叫聲，叫了好一陣子都沒停。", when=("weekday_day",), sound=("wall", "dog_barking")),
            _c("check_hallway", "走廊地上有幾根狗毛，靠近隔壁門口有一點尿騷味。", overlay=("hallway_floor", "dog_hair")),
            _c("check_washer", "打開洗衣機的蓋子，濾網卡著不少狗毛。", key=False),
            # 家庭式整層出租：狗是同層另一戶的，從自己的後陽台看得到隔壁戶的陽台（背景不畫，所以沒有圖層）
            _c("check_laundry", "從後陽台看出去，隔壁戶的陽台角落堆著一包狗飼料和一疊寵物尿布墊，狗一直在叫。"),
        ]),
        ("住很久的長輩", "", [
            _c("listen", "走廊和隔壁都很安靜。", sound=("hallway", "quiet_hall")),
            _c("check_hallway", "信箱整整齊齊，門口貼著住戶互相留的紙條：「幫你收了包裹喔」。", overlay=("mailbox", "notes")),
        ]),
    ],
    "deposit": [
        ("扣清潔費", "清潔費就看房間狀況啊，到時候再說。", [
            _c("read_contract", "押金那條寫「退租時扣除清潔費」，沒寫金額，也沒寫怎麼算。"),
        ]),
        ("未住滿一年押金不退", "大家都這樣寫啦，你住滿就沒事。", [
            _c("read_contract", "押金那條寫著「租期未滿一年押金不予退還」，另外「退租時一律扣冷氣清洗費 1,500 元」。"),
        ]),
        ("一週內全額退還", "", [
            _c("read_contract", "押金那條寫明退租點交後 7 日內退還，可扣款的只有人為損壞，寫得很清楚。"),
        ]),
        ("不開收據", "付現金比較方便啊，我又不會跑掉。", [
            _c("read_contract", "合約裡沒有「已收到押金」的欄位；房東說押金付現金就好，收據不用啦。"),
        ]),
    ],
    "contract": [
        ("先付訂金再看完整合約", "大家都先付訂金啊，不然我怎麼知道你是認真要租。", [
            _c("read_contract", "房東只拿出一頁摘要，說完整合約要先付訂金才給看；摘要上寫「提前解約押金不退」。"),
        ]),
        ("可視情況調漲租金", "那條是寫好看的啦，我很少漲。", [
            _c("read_contract", "合約是房東自己打的，其中一條寫「房東得視情況調整租金」，而且只印了一份。"),
        ]),
        ("定型化契約範本", "", [
            _c("read_contract", "合約是內政部的住宅租賃定型化契約範本，房東說可以讓你帶回去看幾天。"),
        ]),
        ("廣告內容僅供參考", "照片是之前拍的啦，房間都一樣。", [
            _c("read_contract", "合約寫著「廣告內容僅供參考」；對照網路上的照片，房間比照片舊，也比較小。"),
        ]),
    ],
    "repair": [
        ("冷氣已經用了好幾年", "還能用啊，壞了再說。", [
            _c("test_ac", "冷氣開了一會兒才有冷風，機身貼紙寫著 2014 年製。", overlay=("ac", "old_label")),
            _c("hot_water", "熱水等了快一分鐘才來，水溫正常。", key=False),
        ]),
        ("舊瓦斯熱水器", "還能用就不用換啦，用的時候開個窗就好。", [
            _c("hot_water", "熱水器在室內陽台，外殼發黃、標籤寫 2012 年；陽台的窗戶很小，旁邊還堆著紙箱。"),
            _c("check_water", "冷水水壓正常；轉到熱水要等一陣子，水溫忽冷忽熱。", key=False),
        ]),
        ("兩年內換新", "", [
            _c("test_ac", "冷氣很快就有冷風，機身貼紙寫 2024 年製。", overlay=("ac", "new_label")),
            _c("hot_water", "熱水很快就來，熱水器看起來很新。"),
            _c("check_laundry", "後陽台的熱水器外殼很新，側面貼紙寫 2024 年安裝。"),
            _c("test_ac", "冷氣遙控器的背蓋不見了，用膠帶黏著。", herring=True,
               note="遙控器背蓋掉了是小事，不影響冷氣本身。", overlay=("desk", "taped_remote")),
        ]),
        ("一律由房客負責修理", "合約都這樣寫啦，你用的你負責很合理吧。", [
            _c("read_contract", "其中一條寫「房屋內設備損壞一律由承租人負責修繕」。"),
            _c("open_wardrobe", "衣櫃的門有一邊關不太起來，房東說是之前房客弄的。", key=False),
            _c("check_dispenser", "飲水機側面貼著「濾心由房客自行更換」，上一次的紀錄是一年前。", key=False),
            _c("test_ac", "冷氣可以正常運轉，機身看起來有點舊。", key=False, overlay=("ac", "old_label")),
        ]),
    ],
}

RISK_ORDER = list(RISK_VARIANTS)
# 同一動作有多類線索時的合併順序；看合約先描述合約本身，再講押金、修繕條款
ACTION_ORDER = {"read_contract": ["contract", "deposit", "repair"]}


def variant_entry(risk_key, variant):
    """找出這個風險版本在線索表的 (房東解釋, 線索清單)。"""
    for fragment, excuse, clues in CLUES[risk_key]:
        if fragment in variant["truth"]:
            return excuse, clues
    raise KeyError(f"{risk_key} 版本沒有線索：{variant['truth']}")


def _variants_of(scenario):
    return {key: RISK_VARIANTS[key][index] for key, index in scenario["risks"].items()}


def clues_for(scenario, action, slot):
    """這個動作在這個時段會看到的線索：[(風險 key, 線索)]，依固定順序（ACTION_ORDER，其餘照 RISK_ORDER）。"""
    variants = _variants_of(scenario)
    found = []
    first = ACTION_ORDER.get(action, [])
    for key in first + [k for k in RISK_ORDER if k not in first]:
        _, clues = variant_entry(key, variants[key])
        found += [(key, clue) for clue in clues if clue["action"] == action and slot_matches(clue["when"], slot)]
    return found


def _time_sensitive(clue):
    return not set(clue["when"]) <= {"any", "dry"}


def reveals_time_problem(scenario, slot):
    """這個時段能不能看到「只有某些時段才看得到」的問題線索。"""
    for key, variant in _variants_of(scenario).items():
        if variant["kind"] != "risk":
            continue
        _, clues = variant_entry(key, variant)
        if any(c["key"] and _time_sensitive(c) and slot_matches(c["when"], slot) for c in clues):
            return True
    return False


def reveals_any_problem(scenario, slot):
    """這個時段做某個動作，能不能看到這一局任一個問題的 key 線索。"""
    for key, variant in _variants_of(scenario).items():
        if variant["kind"] != "risk":
            continue
        _, clues = variant_entry(key, variant)
        if any(c["key"] and slot_matches(c["when"], slot) for c in clues):
            return True
    return False


def _random_slot(rng, kind):
    spec = SLOT_KINDS[kind]
    return {"kind": kind, "day": rng.choice(spec["days"]), "time": rng.choice(spec["times"]),
            "weather": "rain" if rng.random() < RAIN_CHANCE else "sunny"}


def make_slots(rng, scenario, tries=50):
    """房東提供的 3 個看屋時段。若這一局有「只有某些時段看得到」的問題，至少一個時段看得到。"""
    kinds = [k for k in SLOT_KINDS if k not in PERSONA_AVOID.get(scenario["persona"], [])]
    possible = [_random_slot(random.Random(0), k) for k in kinds]
    need_time = any(reveals_time_problem(scenario, {**s, "weather": w})
                    for s in possible for w in ("sunny", "rain"))
    slots = []
    for _ in range(tries):
        chosen = rng.sample(kinds, 3)
        slots = [_random_slot(rng, kind) for kind in chosen]
        if not need_time or any(reveals_time_problem(scenario, s) for s in slots):
            break
    return slots


def slots_of(state):
    """這一局的看屋時段（開局時就決定，同一局固定）。"""
    return scenario_of(state).get("slots") or CLASSIC_SLOTS


def ensure_slots(scenario):
    """舊情境沒有時段時，依情境內容決定（同樣的情境一定得到同樣的時段）。"""
    if not scenario.get("slots"):
        seed = f"{scenario['persona']}|{scenario['building']}|{sorted(scenario['risks'].items())}"
        scenario["slots"] = make_slots(random.Random(seed), scenario)
    return scenario


def slot_offer_text(state):
    """房東提供時段的那句話（規則固定句，不呼叫模型）。"""
    note = PERSONA_SLOT_NOTE.get(scenario_of(state)["persona"], "")
    options = "、".join(f"{i + 1}. {slot_label(s)}" for i, s in enumerate(slots_of(state)))
    return f"{note}我這幾個時間可以帶你看：{options}。你選一個。"


def vent_text(bath, has_clue=False):
    """浴室通風的描述：依有沒有對外窗、抽風機（scenario.SCENES 的 bathroom）。有線索時不講「沒有霉味」。"""
    smell = "" if has_clue else "聞起來沒有霉味。"
    if bath["window"] and bath["fan"]:
        return "浴室有一扇對外小窗，推得開；抽風機一開就轉，衛生紙貼上去會被吸住。" + smell
    if bath["fan"]:
        return ("浴室沒有窗戶，抽風機一開就轉，衛生紙貼上去會被吸住；空氣有一點潮，洗完澡要記得開著。"
                + ("" if has_clue else "沒有聞到霉味。"))
    if bath["window"]:
        return "浴室沒有抽風機，只靠一扇小窗通風；窗戶推開後比較通風，關著時有一點悶悶的潮濕味。"
    return "浴室沒有窗戶也沒有抽風機，空氣很悶。"


def observe_text(state, action):
    """執行動作後看到的文字（含多類線索合併）、這次看到的線索。"""
    scenario = scenario_of(state)
    slot = state["slot"]
    found = clues_for(scenario, action, slot)
    if action == "check_fire":
        text = f"你看了一下消防設備與逃生路線。房東在旁邊說：「{detail_answer(state, 'fire')}」"
    elif action == "check_washer":
        text = f"你看了一下公共洗衣機。房東說：「{detail_answer(state, 'laundry')}」" + "".join(c["text"] for _, c in found)
    elif action == "check_parking":
        text = (f"樓下路邊畫了一排白色機車格，已經停了不少車。房東說：「{detail_answer(state, 'parking')}」"
                + "".join(c["text"] for _, c in found))
    elif action == "check_vent":   # 先講這間浴室怎麼通風（每棟固定），有線索再接在後面
        text = vent_text(scene_of(state)["bathroom"], bool(found)) + "".join(clue["text"] for _, clue in found)
    elif found:
        text = "".join(clue["text"] for _, clue in found)
    else:
        text = NEUTRAL[action]
    return text, found


def landlord_excuses(state, found):
    """規則模式：看到有問題的 key 線索時，房東的固定解釋（同一類只講一次，最多兩句）。"""
    variants = _variants_of(scenario_of(state))
    lines = []
    for key, clue in found:
        if clue["key"] and variants[key]["kind"] == "risk":
            excuse, _ = variant_entry(key, variants[key])
            if excuse and excuse not in lines:
                lines.append(excuse)
    return lines[:2]


def overlays_of(state):
    """已做過的動作在場景上要畫的狀態圖層（規格 §4）：只含做過的動作；沒有東西要畫的也回一筆 clean，
    讓有問題與沒問題的版本回應結構相同。"""
    building = scenario_of(state)["building"]
    anchors = anchor_boxes(building)
    out = []
    for action in state.get("done_actions", []):
        drawn = [clue["overlay"] for _, clue in clues_for(scenario_of(state), action, state["slot"]) if clue["overlay"]]
        for anchor, layer in drawn or [(None, "clean")]:
            item = {"action": action, "layer": layer, "scene": None, "x": 0, "y": 0, "w": 0, "h": 0}
            if anchor:
                scene, box = anchors[anchor]
                item.update(scene=scene, **box)
            out.append(item)
    return out


# ---------- 聲音示意與時間事件（規格 §5）----------
# 沒有「有問題的聲音」可以安排時，改用一般的環境聲（每次看屋都剛好有一個時間事件，不能從「有沒有事件」猜答案）
AMBIENT_EVENTS = [
    ("window", "scooter_pass", "巷口有一台機車騎過去，聲音一下就過了。"),
    ("hallway", "footsteps", "走廊有人走過，腳步聲很快就不見了。"),
    ("window", "birds", "窗外有幾隻鳥在叫。"),
]
EVENT_MINUTES = (4, 10)          # 時間事件發生在看屋第幾分鐘（含）之間


def listen_sounds(state, found):
    """「安靜待一分鐘」聽到的聲音：[{source, direction, text}]；什麼都沒聽到時也有一筆一般的描述。"""
    sounds = [{"source": "listen", "direction": clue["sound"][0], "text": clue["text"]}
              for _, clue in found if clue["sound"]]
    return sounds or [{"source": "listen", "direction": "room", "text": NEUTRAL["listen"]}]


def plan_timed_event(scenario, slot):
    """這次看屋會在第幾分鐘突然聽到什麼（只存在後端）。同樣的情境＋時段一定得到同樣的事件。
    優先挑這個時段聽得到的「有問題」聲音；沒有就用一般環境聲。"""
    rng = random.Random(f"{scenario['persona']}|{scenario['building']}|{sorted(scenario['risks'].items())}|"
                        f"{slot['kind']}|{slot['day']}|{slot['time']}|{slot['weather']}")
    minute = rng.randint(*EVENT_MINUTES)
    variants = _variants_of(scenario)
    problems = [(key, clue) for key, clue in clues_for(scenario, "listen", slot)
                if clue["sound"] and clue["key"] and variants[key]["kind"] == "risk"]
    if problems:
        key, clue = rng.choice(problems)
        return {"minute": minute, "risk": key, "text": clue["text"], "key": True,
                "direction": clue["sound"][0], "sound_id": clue["sound"][1], "fired": False}
    direction, sound_id, text = rng.choice(AMBIENT_EVENTS)
    return {"minute": minute, "risk": None, "text": text, "key": False,
            "direction": direction, "sound_id": sound_id, "fired": False}


def due_event(state):
    """時間到了、還沒發生過的時間事件；沒有就回 None。"""
    event = state.get("timed_event")
    if not event or event["fired"] or state.get("phase") != "viewing":
        return None
    elapsed = TOTAL_MINUTES - state.get("time_left", TOTAL_MINUTES)
    return event if elapsed >= event["minute"] else None


def sounds_view(state):
    """已經聽到的聲音氣泡（白名單）：來源（listen／timed）、文字、在房間場景的位置。"""
    building = scenario_of(state)["building"]
    out, used = [], {}
    for i, s in enumerate(state.get("sounds", [])):
        point = sound_point(building, s["direction"])
        k = used[s["direction"]] = used.get(s["direction"], -1) + 1    # 同一個方向的第二個氣泡往下移一點
        out.append({"id": i, "source": s["source"], "text": s["text"], "x": point["x"], "y": round(point["y"] + 7 * k, 2)})
    return out


def actions_of(building):
    """這棟建物可以做的觀察動作 id（依 ACTIONS 順序）；廚房的動作只有有 kitchen 場景的建物才有，
    有廚房（後陽台洗衣機）的家庭式沒有「看公共洗衣機」。"""
    has_kitchen = bool(SCENES[building].get("kitchen"))
    return [a for a, spec in ACTIONS.items()
            if (spec["area"] != "廚房" or has_kitchen) and not (a == "check_washer" and has_kitchen)]


NEED_DOWNSTAIRS = {"check_parking"}   # 要先下樓（walk_around）才看得到街景上的東西


def action_status(state, action):
    """(可不可以做, 原因)。"""
    if state.get("phase") != "viewing":
        return False, "現在不是看屋時間"
    if action in state.get("done_actions", []):
        return False, "已看"
    if action in NEED_DOWNSTAIRS and STREET_ACTION not in state.get("done_actions", []):
        return False, "要先下樓繞一圈"
    need = ACTIONS[action]["minutes"]
    if state.get("time_left", TOTAL_MINUTES) < need:
        return False, f"時間不夠（要 {need} 分鐘）"
    return True, ""


SCENE_DIR = "/static/scenes/a/"          # 方案 A：scene_art.py 產生的 SVG 場景
# STREET_ACTION（做過才會送出街景）、TOOL_ACTIONS 與熱區座標定義在 scene_art.py


def scene_view(state):
    """看屋場景（白名單）：四個分頁與圖片網址；街景要下樓看過才給，之前是 None。"""
    building = scenario_of(state)["building"]
    images = {"room": f"{SCENE_DIR}room_{building}.svg", "bathroom": f"{SCENE_DIR}bath_{building}.svg",
              "common": f"{SCENE_DIR}common_{building}.svg", "street": None}
    if SCENES[building].get("kitchen"):
        images["kitchen"] = f"{SCENE_DIR}kitchen_{building}.svg"
    if STREET_ACTION in state.get("done_actions", []):
        images["street"] = f"{SCENE_DIR}{scene_of(state)['street']}.svg"
    return {"tabs": [{"id": key, "label": label} for key, label in scene_tabs(building)], "images": images,
            "hotspots": hotspots(building), "tools": list(TOOL_ACTIONS), "downstairs_action": STREET_ACTION,
            "overlays": overlays_of(state), "sounds": sounds_view(state), "time": {"period": state["slot"]["kind"],
                                                     "rain": state["slot"]["weather"] == "rain",
                                                     "window": window_box(building)}}


def public_view(state):
    """看屋相關的公開資訊（白名單）：時段選項文字、剩餘時間、動作清單、筆記本（只有已看到的觀察結果）。"""
    phase = state.get("phase", "listing")
    slot = state.get("slot")
    actions = []
    for action_id in actions_of(scenario_of(state)["building"]):
        spec = ACTIONS[action_id]
        ok, reason = action_status(state, action_id)
        actions.append({"id": action_id, "area": spec["area"], "label": spec["label"],
                        "minutes": spec["minutes"], "done": action_id in state.get("done_actions", []),
                        "available": ok, "reason": reason})
    return {
        "phase": phase,
        "slots": [slot_label(s) for s in slots_of(state)] if phase == "scheduling" else [],
        "slot": slot_label(slot) if slot else None,
        "time_total": TOTAL_MINUTES,
        "time_left": state.get("time_left", TOTAL_MINUTES),
        "actions": actions if phase == "viewing" else [],
        "notebook": [note["text"] for note in state.get("notebook", [])],
        "scene": scene_view(state) if phase in ("viewing", "deciding") else None,
    }

