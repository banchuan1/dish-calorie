"""
菜品识别热量系统
"""
import ssl
ssl._create_default_https_context = ssl._create_unverified_context

import cv2
import numpy as np
import gradio as gr
import requests
import base64
import json
from collections import defaultdict
from ultralytics import YOLO
from PIL import Image
import os
from datetime import datetime
import matplotlib
matplotlib.rcParams["font.sans-serif"] = ["SimHei"]
matplotlib.rcParams["axes.unicode_minus"] = False
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import io
import tempfile
import hashlib
import pyodbc

TEMP_DIR = tempfile.gettempdir()
BLANK_PIE = Image.new("RGB", (280, 280), "white")
BLANK_IMG = Image.new("RGB", (600, 400), "#ffffff")

API_KEY = "0fqMBrBAD1Mk2k1NEDeF6XCo"
SECRET_KEY = "OJdjDdNRdHgF01uXY2swCAcV6Yhd29Qc"

CONFIDENCE_THRESHOLD = 0.15
DETECTION_CONFIDENCE = 0.3
IOU_THRESHOLD = 0.45

def get_db_connection():
    try:
        conn = pyodbc.connect(
            'DRIVER={ODBC Driver 17 for SQL Server};'
            'SERVER=LAPTOP-TMP9EFTL\\SQLEXPRESS;'
            'DATABASE=DishCalorieDB;'
            'Trusted_Connection=yes;'
        )
        return conn
    except Exception as e:
        print(f"数据库连接失败: {e}")
        return None

def register_user(username, password):
    if not username or not password: return False, "用户名和密码不能为空"
    conn = get_db_connection()
    if not conn: return False, "数据库连接失败"
    try:
        cursor = conn.cursor()
        hashed_pw = hashlib.sha256(password.encode()).hexdigest()
        cursor.execute("INSERT INTO users (username, password) VALUES (?, ?)", (username, hashed_pw))
        conn.commit()
        return True, "注册成功，请登录"
    except pyodbc.IntegrityError:
        return False, "用户名已存在"
    except Exception as e:
        return False, f"注册失败: {e}"
    finally:
        conn.close()

def login_user(username, password):
    if not username or not password: return "empty", "用户名和密码不能为空"
    conn = get_db_connection()
    if not conn: return "error", "数据库连接失败"
    try:
        cursor = conn.cursor()
        hashed_pw = hashlib.sha256(password.encode()).hexdigest()
        cursor.execute("SELECT password FROM users WHERE username = ?", (username,))
        row = cursor.fetchone()
        if not row: return "not_exist", "请先注册后再登录"
        if row[0] != hashed_pw: return "wrong_pwd", "密码错误"
        return "success", "登录成功"
    except Exception as e:
        return "error", f"登录失败: {e}"
    finally:
        conn.close()

FOOD_CALORIE_DB = {
    "米饭": {"kcal": 116, "protein": 2.6, "fat": 0.3, "carbs": 25.9, "weight": 200},
    "馒头": {"kcal": 223, "protein": 7.0, "fat": 1.1, "carbs": 44.2, "weight": 100},
    "面条": {"kcal": 110, "protein": 3.1, "fat": 0.3, "carbs": 22.0, "weight": 250},
    "馄饨": {"kcal": 120, "protein": 6.0, "fat": 3.0, "carbs": 18.0, "weight": 250},
    "炒饭": {"kcal": 190, "protein": 5.0, "fat": 6.0, "carbs": 29.0, "weight": 300},
    "饺子": {"kcal": 240, "protein": 9.0, "fat": 7.0, "carbs": 35.0, "weight": 200},
    "包子": {"kcal": 230, "protein": 8.0, "fat": 5.0, "carbs": 38.0, "weight": 100},
    "宫保鸡丁": {"kcal": 175, "protein": 16.0, "fat": 10.0, "carbs": 5.0, "weight": 300},
    "鱼香肉丝": {"kcal": 155, "protein": 12.0, "fat": 9.0, "carbs": 6.0, "weight": 300},
    "回锅肉": {"kcal": 258, "protein": 13.0, "fat": 21.0, "carbs": 4.0, "weight": 300},
    "红烧肉": {"kcal": 305, "protein": 11.0, "fat": 27.0, "carbs": 5.0, "weight": 300},
    "东坡肉": {"kcal": 305, "protein": 11.0, "fat": 27.0, "carbs": 5.0, "weight": 300},
    "糖醋里脊": {"kcal": 210, "protein": 15.0, "fat": 10.0, "carbs": 15.0, "weight": 300},
    "麻婆豆腐": {"kcal": 125, "protein": 8.0, "fat": 7.0, "carbs": 7.0, "weight": 300},
    "西红柿炒蛋": {"kcal": 85, "protein": 5.0, "fat": 4.0, "carbs": 7.0, "weight": 300},
    "青椒肉丝": {"kcal": 120, "protein": 10.0, "fat": 6.0, "carbs": 6.0, "weight": 300},
    "蒜蓉西兰花": {"kcal": 45, "protein": 3.0, "fat": 2.0, "carbs": 5.0, "weight": 250},
    "地三鲜": {"kcal": 130, "protein": 3.0, "fat": 8.0, "carbs": 12.0, "weight": 300},
    "辣子鸡": {"kcal": 210, "protein": 18.0, "fat": 12.0, "carbs": 6.0, "weight": 300},
    "水煮鱼": {"kcal": 155, "protein": 16.0, "fat": 8.0, "carbs": 4.0, "weight": 350},
    "酸菜鱼": {"kcal": 120, "protein": 15.0, "fat": 5.0, "carbs": 3.0, "weight": 350},
    "烤鱼": {"kcal": 145, "protein": 18.0, "fat": 7.0, "carbs": 2.0, "weight": 400},
    "清蒸鱼": {"kcal": 105, "protein": 18.0, "fat": 3.0, "carbs": 1.0, "weight": 350},
    "炸鸡": {"kcal": 280, "protein": 20.0, "fat": 18.0, "carbs": 10.0, "weight": 250},
    "烤鸭": {"kcal": 260, "protein": 19.0, "fat": 19.0, "carbs": 4.0, "weight": 300},
    "酱牛肉": {"kcal": 195, "protein": 28.0, "fat": 8.0, "carbs": 2.0, "weight": 200},
    "黄焖鸡": {"kcal": 160, "protein": 14.0, "fat": 7.0, "carbs": 10.0, "weight": 400},
    "火锅": {"kcal": 250, "protein": 15.0, "fat": 18.0, "carbs": 8.0, "weight": 500},
    "麻辣烫": {"kcal": 120, "protein": 8.0, "fat": 6.0, "carbs": 10.0, "weight": 400},
    "蛋炒饭": {"kcal": 175, "protein": 5.5, "fat": 5.0, "carbs": 27.0, "weight": 300},
    "奶茶": {"kcal": 65, "protein": 1.0, "fat": 2.0, "carbs": 11.0, "weight": 500},
    "可乐": {"kcal": 43, "protein": 0, "fat": 0, "carbs": 10.6, "weight": 355},
    "蛋糕": {"kcal": 347, "protein": 5.0, "fat": 15.0, "carbs": 47.0, "weight": 100},
    "面包": {"kcal": 313, "protein": 9.0, "fat": 4.0, "carbs": 55.0, "weight": 80},
    "冰淇淋": {"kcal": 200, "protein": 3.5, "fat": 11.0, "carbs": 24.0, "weight": 100},
    "蛋挞": {"kcal": 300, "protein": 5.0, "fat": 17.0, "carbs": 32.0, "weight": 80},
    "苹果": {"kcal": 53, "protein": 0.2, "fat": 0.2, "carbs": 13.8, "weight": 200},
    "香蕉": {"kcal": 93, "protein": 1.1, "fat": 0.3, "carbs": 22.8, "weight": 120},
    "橙子": {"kcal": 48, "protein": 0.9, "fat": 0.1, "carbs": 11.8, "weight": 180},
    "西瓜": {"kcal": 31, "protein": 0.6, "fat": 0.1, "carbs": 6.8, "weight": 300},
    "鸡蛋": {"kcal": 144, "protein": 13.3, "fat": 8.8, "carbs": 2.8, "weight": 50},
    "鸡腿": {"kcal": 181, "protein": 16.0, "fat": 13.0, "carbs": 0, "weight": 120},
    "鸡翅": {"kcal": 200, "protein": 17.0, "fat": 13.0, "carbs": 4.0, "weight": 100},
    "鸡胸肉": {"kcal": 133, "protein": 31.0, "fat": 1.2, "carbs": 0, "weight": 150},
    "牛排": {"kcal": 220, "protein": 26.0, "fat": 12.0, "carbs": 0, "weight": 200},
    "三明治": {"kcal": 250, "protein": 12.0, "fat": 10.0, "carbs": 28.0, "weight": 200},
    "汉堡": {"kcal": 295, "protein": 17.0, "fat": 14.0, "carbs": 24.0, "weight": 200},
    "披萨": {"kcal": 266, "protein": 11.0, "fat": 10.0, "carbs": 33.0, "weight": 200},
    "意大利面": {"kcal": 158, "protein": 5.8, "fat": 3.4, "carbs": 26.0, "weight": 300},
    "沙拉": {"kcal": 50, "protein": 2.0, "fat": 2.0, "carbs": 6.0, "weight": 250},
    "寿司": {"kcal": 150, "protein": 4.0, "fat": 1.0, "carbs": 28.0, "weight": 200},
    "薯条": {"kcal": 319, "protein": 3.4, "fat": 14.7, "carbs": 41.0, "weight": 150},
    "汤": {"kcal": 30, "protein": 1.0, "fat": 0.5, "carbs": 5.0, "weight": 300},
    "紫菜蛋花汤": {"kcal": 25, "protein": 2.0, "fat": 0.5, "carbs": 3.0, "weight": 300},
    "蒸蛋": {"kcal": 60, "protein": 4.0, "fat": 3.5, "carbs": 3.0, "weight": 150},
    "荷包蛋": {"kcal": 196, "protein": 13.0, "fat": 15.0, "carbs": 1.0, "weight": 50},
    "茶叶蛋": {"kcal": 140, "protein": 12.0, "fat": 9.0, "carbs": 2.0, "weight": 50},
    "粽子": {"kcal": 195, "protein": 4.0, "fat": 2.0, "carbs": 40.0, "weight": 150},
    "月饼": {"kcal": 420, "protein": 6.0, "fat": 16.0, "carbs": 62.0, "weight": 100},
    "汤圆": {"kcal": 230, "protein": 4.0, "fat": 5.0, "carbs": 42.0, "weight": 150},
    "春卷": {"kcal": 230, "protein": 6.0, "fat": 10.0, "carbs": 29.0, "weight": 100},
    "羊肉串": {"kcal": 210, "protein": 20.0, "fat": 14.0, "carbs": 2.0, "weight": 100},
    "烤鸡翅": {"kcal": 220, "protein": 18.0, "fat": 14.0, "carbs": 6.0, "weight": 100},
    "烤红薯": {"kcal": 90, "protein": 1.6, "fat": 0.2, "carbs": 21.0, "weight": 200},
    "粥": {"kcal": 46, "protein": 1.1, "fat": 0.2, "carbs": 9.7, "weight": 300},
    "干煸豆角": {"kcal": 95, "protein": 3.0, "fat": 5.0, "carbs": 9.0, "weight": 250},
    "醋溜白菜": {"kcal": 35, "protein": 2.0, "fat": 1.0, "carbs": 5.0, "weight": 250},
    "东坡肘子": {"kcal": 280, "protein": 18.0, "fat": 22.0, "carbs": 3.0, "weight": 350},
}

FOOD_GROUPS = {
    "红烧肉": ["红烧肉", "东坡肉", "黑猪肉", "土猪肉", "招牌茶香肉", "把子肉", "扣肉", "五花肉"],
    "西红柿炒蛋": ["西红柿炒蛋", "西红柿炒鸡蛋", "番茄炒蛋", "番茄炒鸡蛋"],
    "米饭": ["米饭", "白米饭", "白饭", "蒸米饭"],
    "馄饨": ["馄饨", "抄手", "云吞"],
    "面条": ["面条", "面", "拉面", "汤面", "拌面", "捞面"],
    "炒饭": ["炒饭", "蛋炒饭", "扬州炒饭", "什锦炒饭"],
    "饺子": ["饺子", "水饺", "蒸饺", "煎饺"],
    "炸鸡": ["炸鸡", "炸鸡腿", "炸鸡翅", "鸡米花", "韩式炸鸡"],
    "火锅": ["火锅", "麻辣火锅", "清汤火锅", "鸳鸯锅"],
    "包子": ["包子", "肉包", "菜包", "小笼包"],
    "汤": ["汤", "紫菜蛋花汤", "西红柿蛋汤", "排骨汤", "鸡汤", "蛋花汤"],
    "鸡蛋": ["鸡蛋", "蒸蛋", "荷包蛋", "茶叶蛋", "卤蛋"],
    "鸡腿": ["鸡腿", "烤鸡腿", "卤鸡腿", "炸鸡腿"],
    "鸡翅": ["鸡翅", "烤鸡翅", "炸鸡翅", "卤鸡翅"],
    "非菜": ["非菜", "葱", "葱花", "香菜", "蒜末", "辣椒", "配菜", "装饰"],
}

FOOD_RELATED_CLASSES = [
    "bowl", "cup", "plate", "dining table", "pizza", "hot dog",
    "sandwich", "apple", "orange", "banana", "broccoli", "carrot",
    "cake", "donut", "bottle", "wine glass"
]

class FoodObjectDetector:
    def __init__(self):
        print("Loading YOLO...")
        try: self.model = YOLO("yolo11n.pt")
        except: self.model = YOLO("yolov8n.pt")
        print("YOLO模型加载完成")

    def detect(self, image):
        results = self.model(image, conf=DETECTION_CONFIDENCE, iou=IOU_THRESHOLD)
        regions = []
        for r in results:
            if r.boxes is not None:
                for box in r.boxes:
                    cls = self.model.names[int(box.cls[0])]
                    if cls in FOOD_RELATED_CLASSES:
                        x1,y1,x2,y2 = map(int, box.xyxy[0].tolist())
                        regions.append({"bbox":[x1,y1,x2,y2],"class":cls,"conf":float(box.conf[0])})
        if not regions:
            h,w = image.shape[:2]
            regions.append({"bbox":[0,0,w,h],"class":"whole_image","conf":1.0})
        return regions

class BaiduRecognizer:
    def __init__(self, ak, sk):
        self.ak=ak; self.sk=sk; self.token=None; self._auth()

    def _auth(self):
        try:
            resp = requests.post("https://aip.baidubce.com/oauth/2.0/token",
                params={"grant_type":"client_credentials","client_id":self.ak,"client_secret":self.sk}).json()
            self.token = resp.get("access_token")
            print("百度API鉴权成功" if self.token else "百度API鉴权失败")
        except: self.token = None

    def recognize(self, img):
        if not self.token: self._auth()
        if not self.token: return []
        _,enc = cv2.imencode('.jpg', img)
        b64 = base64.b64encode(enc).decode()
        try:
            resp = requests.post("https://aip.baidubce.com/rest/2.0/image-classify/v2/dish",
                params={"access_token":self.token},
                data={"image":b64,"top_num":5,"filter_threshold":0.1}).json()
            if resp.get("error_code")==110:
                self._auth(); return self.recognize(img)
            if "result" in resp:
                return [{"name":item["name"].replace("（菜品）","").replace("菜品","").strip(),
                    "confidence":float(item.get("probability",0.5))} for item in resp["result"]]
        except: return []

def merge(dets):
    if not dets: return []
    f = [d for d in dets if d['confidence']>=CONFIDENCE_THRESHOLD]
    if not f: return []
    groups = defaultdict(list)
    for d in f:
        g = d['name']
        for gn,aliases in FOOD_GROUPS.items():
            for a in aliases:
                if a in d['name'] or d['name'] in a: g=gn; break
        groups[g].append(d)
    merged = []
    for g,items in groups.items():
        best = max(items,key=lambda x:x['confidence'])
        best['name']=g; merged.append(best)
    merged.sort(key=lambda x:x['confidence'],reverse=True)
    return [m for m in merged if m['name']!='非菜']

def calc_nutrition(name, weight):
    matched = None
    if name in FOOD_CALORIE_DB: matched=name
    else:
        for dbn in FOOD_CALORIE_DB:
            if dbn in name or name in dbn: matched=dbn; break
    if not matched: return None
    info = FOOD_CALORIE_DB[matched]
    return {'weight_g':round(weight,1),'calories':round((weight/100)*info['kcal'],1),
        'protein':round((weight/100)*info['protein'],1),'fat':round((weight/100)*info['fat'],1),
        'carbs':round((weight/100)*info['carbs'],1)}

detector = FoodObjectDetector()
recognizer = BaiduRecognizer(API_KEY, SECRET_KEY)

USER_HISTORY_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "user_history")
os.makedirs(USER_HISTORY_DIR, exist_ok=True)

def get_history_file(username):
    return os.path.join(USER_HISTORY_DIR, f"{username}.json")

def load_history(username=None):
    if not username: return []
    filepath = get_history_file(username)
    if os.path.exists(filepath):
        try:
            with open(filepath,"r",encoding="utf-8") as f:
                data = json.load(f)
                return data if isinstance(data,list) else []
        except: return []
    return []

def save_history(username, record):
    if not username: return
    filepath = get_history_file(username)
    history = load_history(username)
    history.insert(0, record)
    if len(history)>50: history = history[:50]
    with open(filepath,"w",encoding="utf-8") as f:
        json.dump(history,f,ensure_ascii=False,indent=2)

def process_single_image(img_bgr):
    regions = detector.detect(img_bgr)
    all_dets = []
    for reg in regions:
        x1,y1,x2,y2 = reg['bbox']
        crop = img_bgr[y1:y2,x1:x2]
        if crop.shape[0]<30 or crop.shape[1]<30: continue
        all_dets.extend(recognizer.recognize(crop))
    return merge(all_dets)

def make_donut_chart(protein, fat, carbs):
    try:
        plt.close('all')
        values = [protein, fat, carbs]
        colors = ['#FF6384','#FFCE56','#36A2EB']
        total = max(sum(values),1)
        fig,ax = plt.subplots(figsize=(2.8,2.8))
        ax.pie(values,labels=None,colors=colors,startangle=90,
            autopct=lambda p: f'{p:.1f}%' if p>2 else '',pctdistance=0.7)
        ax.add_artist(plt.Circle((0,0),0.5,color='white'))
        ax.text(0,0.15,f'{total:.0f}g',ha='center',va='center',fontsize=14,fontweight='bold',color='#333')
        ax.text(0,-0.18,'总量',ha='center',va='center',fontsize=9,color='#888')
        ax.axis('equal')
        buf = io.BytesIO()
        plt.savefig(buf,format='png',bbox_inches='tight',transparent=True,dpi=150)
        plt.close(fig)
        buf.seek(0)
        pie_pil = Image.open(buf).copy()
        buf.close()
        return pie_pil
    except: return BLANK_PIE

def build_outputs(pil_img, name, conf, data, nut, msg):
    cal_h = f'**🔥 热量**\n\n## {nut["calories"]} 千卡'
    pro_h = f'🔴 蛋白质 | **{nut["protein"]} g**'
    fat_h = f'🟡 脂肪 | **{nut["fat"]} g**'
    cb_h = f'🔵 碳水化合物 | **{nut["carbs"]} g**'
    pie_img = make_donut_chart(nut['protein'],nut['fat'],nut['carbs'])
    conf_md = f'置信度 {conf*100:.0f}%' if conf>0 else ''
    name_md = f'## {name}\n\n{conf_md}'
    lg = '🔴 蛋白质 &nbsp;&nbsp; 🟡 脂肪 &nbsp;&nbsp; 🔵 碳水'
    return (pil_img,name_md,data['weight'],cal_h,pro_h,fat_h,cb_h,pie_img,data,'',lg)

def reset_all_outputs():
    return (None,BLANK_IMG,'## --',300,'**🔥 热量**\n\n## -- 千卡',
        '🔴 蛋白质 | **-- g**','🟡 脂肪 | **-- g**','🔵 碳水化合物 | **-- g**',
        BLANK_PIE,None,'','','🔴 蛋白质 &nbsp;&nbsp; 🟡 脂肪 &nbsp;&nbsp; 🔵 碳水',
        '<div style="text-align:center;color:#999;padding:40px;">请先登录查看个人记录</div>','')

def create_ui():
    css = """
    footer {display: none !important;}
    body,.gradio-container {background:#f5f6f8 !important; font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,sans-serif;}
    .login-card {max-width:400px; margin:80px auto; text-align:center;}
    .upload-card {max-width:440px; margin:0 auto; text-align:left;}
    .upload-card .gradio-image {background:transparent !important; border:none !important;}
    .upload-card .gradio-image .wrap {background:#ffffff !important; border:1px dashed #cccccc !important; border-radius:12px !important;}
    .upload-card button {background:#4CAF50 !important; color:#fff !important; border:none !important; border-radius:10px !important; font-weight:600 !important; font-size:1.05em !important;}
    .top-bar {display:flex; justify-content:space-between; align-items:center; padding:8px 16px 0;}
    .btn-logout {background:#e8e8e8 !important; color:#555 !important; border:none !important; border-radius:8px !important; font-size:0.85em !important;}
    .loading-tip {background:#ffffff; color:#2E7D32; text-align:left; padding:12px; border-radius:10px; font-weight:600; margin:10px 0; max-width:440px; border:1px solid #ddd;}
    .tip-row {display:flex; gap:8px; align-items:center;}
    .jump-btn {background:#2E7D32 !important; color:#fff !important; border:none !important; border-radius:8px !important; padding:8px 16px !important; font-weight:600 !important; font-size:0.9em !important; white-space:nowrap;}
    .weight-row {display:flex !important; align-items:center; gap:6px; margin:8px 0;}
    .weight-row button {min-width:38px !important; height:38px !important; padding:0 !important; border-radius:8px !important; font-size:1.2em !important; background:#f8f8f8 !important; border:1px solid #ccc !important; color:#333 !important;}
    .weight-row input {width:72px !important; text-align:center; border:1px solid #ddd; border-radius:8px; height:38px; font-size:1em; font-weight:600; background:#fff;}
    .unit-text {font-size:0.9em; color:#666;}
    .btn-confirm {background:#4CAF50 !important; color:#fff !important; border:none !important; border-radius:8px !important; font-weight:600 !important; padding:8px 14px !important; font-size:0.85em !important;}
    .btn-row {display:flex; gap:12px; margin-top:8px;}
    .btn-row button {flex:1; border-radius:10px !important; font-weight:600 !important; padding:14px !important;}
    .btn-save {background:#4CAF50 !important; color:#fff !important; border:none !important;}
    .toast {background:#4CAF50; color:#fff; text-align:center; padding:10px; border-radius:10px; font-weight:600; margin-top:8px;}
    .history-item {background:#fff; border-radius:12px; padding:14px; margin:8px 0; box-shadow:0 1px 4px rgba(0,0,0,0.04);}
    .history-item .h-name {font-weight:700; font-size:1.05em; color:#1a1a2e;}
    .history-item .h-info {color:#888; font-size:0.85em; margin-top:4px;}
    .history-item .h-cal {font-weight:700; color:#4CAF50;}
    .food-title-md h1,.food-title-md p {font-size:1.3em !important; font-weight:800 !important; color:#1a1a2e !important; margin:0 !important;}
    .cal-box-md {background:#f8f8f8; border-radius:14px; padding:16px 20px; text-align:center;}
    .cal-box-md p {margin:0 !important;}
    .cal-box-md h2 {font-size:2em !important; font-weight:800 !important; color:#1B5E20 !important; margin:0 !important;}
    .nutri-row-md {background:#f8f8f8; border-radius:10px; padding:10px 14px; margin-bottom:6px;}
    .nutri-row-md p {margin:0 !important; color:#555; font-size:0.9em;}
    .legend-md p {color:#666; font-size:0.85em;}
    .login-error {color:#e53935 !important; font-weight:600 !important; text-align:center !important;}
    @media (max-width:640px) {.section-row {flex-direction:column-reverse !important;}}
    """
    with gr.Blocks(title="菜品热量检测") as demo:
        current_result = gr.State(value=None)
        current_user = gr.State(value=None)

        with gr.Column(visible=True) as login_page:
            gr.HTML('<div class="login-card"><h2>菜品热量检测系统</h2></div>')
            with gr.Column(elem_classes=["login-card"]):
                login_msg = gr.Markdown("", elem_classes=["login-error"])
                username_input = gr.Textbox(label="用户名",placeholder="请输入用户名")
                password_input = gr.Textbox(label="密码",placeholder="请输入密码",type="password")
                with gr.Row():
                    show_pwd_btn = gr.Button("显示密码",size="sm")
                with gr.Row():
                    login_btn = gr.Button("登录",variant="primary",size="sm")
                    register_btn = gr.Button("注册",variant="secondary",size="sm")

        with gr.Column(visible=False) as main_page:
            tab_component = gr.Tabs()
            with gr.Row(elem_classes=["top-bar"]):
                user_display = gr.Markdown("",elem_classes=["user-info"])
                logout_btn = gr.Button("退出登录",elem_classes=["btn-logout"],size="sm")

            with tab_component:
                with gr.TabItem("上传识别"):
                    gr.HTML('<div style="text-align:left;font-size:1.3em;font-weight:700;color:#1a1a2e;padding:10px 0 4px;">菜品热量检测</div>')
                    gr.HTML('<div style="text-align:left;color:#888;font-size:0.85em;margin-bottom:8px;">上传图片自动识别菜品热量</div>')
                    with gr.Column(elem_classes=["upload-card"]):
                        loading_tip = gr.Markdown("",elem_classes=["loading-tip"])
                        with gr.Row(elem_classes=["tip-row"]):
                            jump_btn = gr.Button("点击查看",elem_classes=["jump-btn"],visible=False)
                        file_input = gr.Image(label="上传或拍摄菜品图片",sources=["upload","webcam"],type="pil",height=260)
                        recognize_btn = gr.Button("开始识别",variant="primary",size="lg")

                with gr.TabItem("识别结果"):
                    with gr.Column():
                        with gr.Row():
                            with gr.Column(scale=1):
                                result_img = gr.Image(label="",show_label=False,height=220,type="pil")
                            with gr.Column(scale=1):
                                food_name_display = gr.Markdown('## --',elem_classes=["food-title-md"])
                                with gr.Row(elem_classes=["weight-row"]):
                                    weight_minus = gr.Button("−",size="sm")
                                    weight_input = gr.Number(value=300,minimum=1,maximum=5000,step=10,label="",show_label=False)
                                    weight_plus = gr.Button("+",size="sm")
                                    gr.HTML('<span class="unit-text">克</span>')
                                    confirm_weight_btn = gr.Button("确认",size="sm")
                        with gr.Row():
                            with gr.Column(scale=1):
                                pie_chart = gr.Image(label="",show_label=False,height=240,type="pil")
                                legend_html = gr.Markdown('🔴 蛋白质 &nbsp;&nbsp; 🟡 脂肪 &nbsp;&nbsp; 🔵 碳水',elem_classes=["legend-md"])
                            with gr.Column(scale=1):
                                calorie_display = gr.Markdown('**🔥 热量**\n\n## -- 千卡',elem_classes=["cal-box-md"])
                                protein_display = gr.Markdown('🔴 蛋白质 | **-- g**',elem_classes=["nutri-row-md"])
                                fat_display = gr.Markdown('🟡 脂肪 | **-- g**',elem_classes=["nutri-row-md"])
                                carbs_display = gr.Markdown('🔵 碳水化合物 | **-- g**',elem_classes=["nutri-row-md"])
                        save_status = gr.Markdown('')
                        with gr.Row(elem_classes=["btn-row"]):
                            save_btn = gr.Button("保存到热量记录",elem_classes=["btn-save"])

                with gr.TabItem("历史记录"):
                    history_display = gr.Markdown('<div style="text-align:center;color:#999;padding:40px;">请先登录查看个人记录</div>')
                    with gr.Row():
                        clear_history_btn = gr.Button("清除记录",variant="secondary")

        show_pwd_state = gr.State(value=False)
        def toggle_password(state):
            new_state = not state
            return gr.update(type="text" if new_state else "password"), "隐藏密码" if new_state else "显示密码", new_state
        show_pwd_btn.click(fn=toggle_password,inputs=[show_pwd_state],outputs=[password_input,show_pwd_btn,show_pwd_state])

        def load_history_html(username):
            if not username: return '请先登录查看个人记录'
            history = load_history(username)
            if not history: return '暂无历史记录，保存识别记录后将展示在这里'
            html = ""
            for r in history[:30]:
                html += f'**{r.get("name","")}**  \n'
                html += f'{r.get("time","")} | {r.get("weight","")}g | **{r.get("calories","")} kcal**  \n'
                html += f'蛋白质 {r.get("protein","")}g | 脂肪 {r.get("fat","")}g | 碳水 {r.get("carbs","")}g  \n\n'
            return html

        # 【修复】失败分支中 main_page 使用 gr.update() 保持原值
        def do_login(username, password):
            status, msg = login_user(username, password)
            if status == "success":
                hist_html = load_history_html(username)
                return (gr.update(visible=False), gr.update(visible=True), username,
                    f'当前用户：**{username}**', "", "", hist_html, gr.update(visible=False), "")
            else:
                return (gr.update(visible=True), gr.update(), None,
                    gr.update(), "", "", gr.update(), gr.update(visible=False), msg)
        login_btn.click(fn=do_login, inputs=[username_input, password_input],
            outputs=[login_page, main_page, current_user, user_display, username_input, password_input, history_display, jump_btn, login_msg]
        ).then(
            fn=None,
            inputs=[],
            outputs=[],
            js="""
            () => {
                setTimeout(() => {
                    const jumpBtn = document.querySelector('.jump-btn');
                    if (jumpBtn) {
                        jumpBtn.style.display = 'none';
                        jumpBtn.setAttribute('data-hidden', 'true');
                    }
                    const tabNavButtons = document.querySelectorAll('.tab-nav button');
                    if (tabNavButtons.length >= 1) {
                        tabNavButtons[0].click();
                    }
                }, 300);
            }
            """
        )

        def do_register(username, password):
            success, msg = register_user(username, password)
            color = "green" if success else "red"
            return f'<span style="color:{color};">{msg}</span>',"",""
        register_btn.click(fn=do_register,inputs=[username_input,password_input],outputs=[login_msg,username_input,password_input])

        def do_logout():
            reset = reset_all_outputs()
            return (gr.update(visible=True), gr.update(visible=False), None,
                    reset[0], "", "",
                    "",
                    '<div style="text-align:center;color:#999;padding:40px;">请先登录查看个人记录</div>',
                    reset[1], reset[2], reset[3],
                    reset[4], reset[5], reset[6], reset[7],
                    reset[8],
                    reset[9], reset[10], reset[11],
                    "",
                    gr.update(visible=False))
        logout_btn.click(fn=do_logout,
            outputs=[login_page, main_page, current_user, file_input, username_input, password_input,
                login_msg, history_display, result_img, food_name_display, weight_input,
                calorie_display, protein_display, fat_display, carbs_display, pie_chart,
                current_result, save_status, legend_html, loading_tip, jump_btn])

        def on_recognize(pil_img):
            if pil_img is None:
                return (BLANK_IMG,'## --',300,'**🔥 热量**\n\n## -- 千卡',
                    '🔴 蛋白质 | **-- g**','🟡 脂肪 | **-- g**','🔵 碳水化合物 | **-- g**',
                    BLANK_PIE,'','','🔴 蛋白质 &nbsp;&nbsp; 🟡 脂肪 &nbsp;&nbsp; 🔵 碳水',gr.update(visible=False))
            img_np = np.array(pil_img)
            img_bgr = cv2.cvtColor(img_np,cv2.COLOR_RGB2BGR)
            merged = process_single_image(img_bgr)
            if not merged:
                return (pil_img,'## 未识别出菜品',300,'**🔥 热量**\n\n## -- 千卡',
                    '🔴 蛋白质 | **-- g**','🟡 脂肪 | **-- g**','🔵 碳水化合物 | **-- g**',
                    BLANK_PIE,'','','🔴 蛋白质 &nbsp;&nbsp; 🟡 脂肪 &nbsp;&nbsp; 🔵 碳水',gr.update(visible=False))
            best = merged[0]
            name = best['name']
            dw = FOOD_CALORIE_DB.get(name,{}).get('weight',300)
            nut = calc_nutrition(name,dw)
            if not nut:
                empty_data = {"name":name,"weight":dw,"calories":0,"protein":0,"fat":0,"carbs":0}
                return (pil_img,f'## {name}',dw,'**🔥 热量**\n\n## -- 千卡',
                    '🔴 蛋白质 | **-- g**','🟡 脂肪 | **-- g**','🔵 碳水化合物 | **-- g**',
                    BLANK_PIE,empty_data,'','🔴 蛋白质 &nbsp;&nbsp; 🟡 脂肪 &nbsp;&nbsp; 🔵 碳水',gr.update(visible=True))
            data = {"name":name,"weight":dw,"calories":nut['calories'],"protein":nut['protein'],
                "fat":nut['fat'],"carbs":nut['carbs']}
            out = build_outputs(pil_img,name,best['confidence'],data,nut,"")
            return (*out,gr.update(visible=True))

        def save_record(data, username):
            if data is None or not username: return "",load_history_html(username)
            save_history(username,{"time":datetime.now().strftime("%m-%d %H:%M"),**data})
            return '已保存成功！',load_history_html(username)

        def update_weight(action,w,data):
            if data is None:
                return (w,'**🔥 热量**\n\n## -- 千卡','🔴 蛋白质 | **-- g**','🟡 脂肪 | **-- g**',
                    '🔵 碳水化合物 | **-- g**',BLANK_PIE,'','','🔴 蛋白质 &nbsp;&nbsp; 🟡 脂肪 &nbsp;&nbsp; 🔵 碳水')
            nw = max(1,w-10) if action=="minus" else (min(5000,w+10) if action=="plus" else w)
            nut = calc_nutrition(data['name'],nw)
            if nut:
                data.update({'weight':nw,'calories':nut['calories'],'protein':nut['protein'],
                    'fat':nut['fat'],'carbs':nut['carbs']})
                out = build_outputs(BLANK_IMG,"",0,data,nut,"")[2:]
                return out
            return (nw,'**🔥 热量**\n\n## -- 千卡','🔴 蛋白质 | **-- g**','🟡 脂肪 | **-- g**',
                '🔵 碳水化合物 | **-- g**',BLANK_PIE,data,'','🔴 蛋白质 &nbsp;&nbsp; 🟡 脂肪 &nbsp;&nbsp; 🔵 碳水')

        def clear_all_history(username):
            if username:
                filepath = get_history_file(username)
                if os.path.exists(filepath): os.remove(filepath)
            return '暂无历史记录，保存识别记录后将展示在这里'

        # 跳转按钮
        jump_btn.click(
            fn=None,
            inputs=[],
            outputs=[],
            js="""
            () => {
                setTimeout(() => {
                    const tabNavButtons = document.querySelectorAll('.tab-nav button');
                    if (tabNavButtons.length >= 2) {
                        tabNavButtons[1].click();
                        return;
                    }
                    
                    const tablist = document.querySelector('[role="tablist"]');
                    if (tablist) {
                        const tabs = tablist.querySelectorAll('[role="tab"]');
                        if (tabs.length >= 2) {
                            tabs[1].click();
                            return;
                        }
                    }
                    
                    const allButtons = document.querySelectorAll('button');
                    for (let btn of allButtons) {
                        if (btn.textContent.trim() === '识别结果') {
                            btn.click();
                            break;
                        }
                    }
                }, 200);
            }
            """
        )

        # 识别按钮
        recognize_btn.click(
            fn=lambda: ('AI正在识别中，请稍候...',gr.update(visible=False)),
            outputs=[loading_tip,jump_btn]
        ).then(
            fn=on_recognize,inputs=[file_input],
            outputs=[result_img,food_name_display,weight_input,calorie_display,
                protein_display,fat_display,carbs_display,pie_chart,current_result,save_status,legend_html,jump_btn],
            queue=True
        ).then(
            fn=lambda res: ('识别成功，请查看识别结果',gr.update(visible=True)) if (res is not None) else ('识别失败，未识别到菜品，请重新上传',gr.update(visible=False)),
            inputs=[current_result],outputs=[loading_tip,jump_btn]
        ).then(
            fn=None,
            inputs=[],
            outputs=[],
            js="""
            () => {
                setTimeout(() => {
                    const jumpBtn = document.querySelector('.jump-btn');
                    if (jumpBtn && jumpBtn.getAttribute('data-hidden') === 'true') {
                        jumpBtn.style.display = '';
                        jumpBtn.removeAttribute('data-hidden');
                    }
                }, 200);
            }
            """
        )

        weight_minus.click(fn=lambda w,d: update_weight("minus",w,d),inputs=[weight_input,current_result],
            outputs=[weight_input,calorie_display,protein_display,fat_display,carbs_display,
                pie_chart,current_result,save_status,legend_html],queue=True)
        weight_plus.click(fn=lambda w,d: update_weight("plus",w,d),inputs=[weight_input,current_result],
            outputs=[weight_input,calorie_display,protein_display,fat_display,carbs_display,
                pie_chart,current_result,save_status,legend_html],queue=True)
        confirm_weight_btn.click(fn=lambda w,d: update_weight("confirm",w,d),inputs=[weight_input,current_result],
            outputs=[weight_input,calorie_display,protein_display,fat_display,carbs_display,
                pie_chart,current_result,save_status,legend_html],queue=True)

        save_btn.click(fn=save_record,inputs=[current_result,current_user],outputs=[save_status,history_display],queue=True)
        clear_history_btn.click(fn=clear_all_history,inputs=[current_user],outputs=[history_display],queue=True)

        def tab_switch_handler(evt: gr.SelectData):
            if evt.index == 2: return load_history_html(current_user.value)
            return gr.update()
        tab_component.select(fn=tab_switch_handler,outputs=[history_display])

    return demo,css

if __name__ == "__main__":
    print("提示：请确保SQL Server中已创建DishCalorieDB数据库和users表")
    demo,css_text = create_ui()
    demo.queue(max_size=10)
    demo.launch(inbrowser=True, share=True, css=css_text)