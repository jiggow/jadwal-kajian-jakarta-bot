import os
import re
import sys
import json
import time
import html
import hashlib
import datetime
from io import BytesIO
from collections import Counter
from concurrent.futures import ThreadPoolExecutor

import requests
from PIL import Image, ImageDraw, ImageFont, ImageStat

# log langsung tampil di GitHub Actions (tanpa buffering) supaya kelihatan progres/macetnya
try:
    sys.stdout.reconfigure(line_buffering=True)
except Exception:
    pass

# =====================================================================
# KONFIGURASI
# =====================================================================
BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN")
CHANNEL_ID = os.getenv("TELEGRAM_CHANNEL_ID", "@KajianSunnahJakarta")
BUFFER_ACCESS_TOKEN = os.getenv("BUFFER_ACCESS_TOKEN", "").strip()

SOURCES_TELEGRAM = ["jadwalkajianID", "anbofficial", "firanda_andirja"]

MAX_POSTERS = 300
MAX_PAGES_PER_SOURCE = 40        # batas halaman t.me/s per sumber
DATE_LOOKBACK_DAYS = 5           # poster yg caption-nya menyebut TANGGAL HARI INI boleh diposting s/d N hari sebelumnya
WEEKDAY_LOOKBACK_DAYS = 3        # caption yg hanya menyebut NAMA HARI ini (tanpa tanggal)
ACCEPT_UNKNOWN_REGION = False    # False = WAJIB ada nama wilayah Jabodetabek di caption (anti bocor). True = longgar
TARGET_MIN_LONG_SIDE = 1280      # gambar yg lebih kecil di-upscale (LANCZOS) sampai sisi terpanjang segini
SEND_AS_DOCUMENT = False         # True = kirim sbg file (kualitas ASLI, tanpa kompresi Telegram), tampil sbg file bukan galeri
DOWNLOAD_WORKERS = 8
FETCH_TIME_BUDGET = 150          # detik maksimum membaca feed per sumber (anti-macet)
PNG_MAX_BYTES = 3 * 1024 * 1024  # PNG lebih besar dari ini -> JPEG q95 supaya upload cepat
MIN_SIDE = 500                   # gambar ditolak jika KEDUA sisi < MIN_SIDE
MAX_ASPECT = 2.0                 # lebar/tinggi > ini dianggap banner (16:9 = 1.78 tetap lolos)
DHASH_MAX_DIST = 4               # dari 256 bit; hanya membuang duplikat yang nyaris identik

WIB = datetime.timezone(datetime.timedelta(hours=7))

JABODETABEK_REGIONS = [
    "jabodetabek",
    # Jakarta
    "jakarta", "jaksel", "jaktim", "jakbar", "jakpus", "jakut", "dki",
    "tebet", "mega kuningan", "kuningan timur", "kuningan barat", "kuningan city", "kebayoran", "blok m", "cempaka putih", "pondok kelapa",
    "ceger", "cilangkap", "rawamangun", "matraman", "pasar minggu", "kalibata",
    "jagakarsa", "mampang", "pancoran", "setiabudi", "tanah abang", "kelapa gading",
    "sunter", "kemayoran", "palmerah", "kebon jeruk", "kembangan", "grogol", "krukut",
    "buncit", "pejaten", "condet", "meruya", "srengseng", "cipete", "gandaria",
    "cilandak", "ragunan", "kemang", "senopati", "menteng", "salemba", "pluit", "ancol",
    "cipinang", "klender", "duren sawit", "pulogadung", "jatinegara", "cakung",
    "lebak bulus", "fatmawati", "pondok indah", "pondok labu", "cipayung", "ciracas",
    "kramat jati", "gambir", "cawang", "kampung melayu",
    "lenteng agung", "tanjung priok", "cengkareng", "kalideres", "tambora", "senen",
    "cikini", "duren tiga", "kebayoran lama", "kebayoran baru", "pesanggrahan",
    # Bogor & Sekitarnya
    "bogor", "cibinong", "cileungsi", "sentul", "gunung putri", "bojonggede",
    "parung", "sukaraja", "dramaga", "ciawi", "jonggol", "tegal gundil", "ciomas",
    "citeureup", "babakan madang",
    # Depok
    "depok", "cinere", "sawangan", "margonda", "cimanggis", "beji", "sukmajaya",
    "cilodong", "tapos", "bojongsari", "citayam", "pekapuran", "sukatani", "limo",
    # Tangerang & Tangsel
    "tangerang", "tangsel", "tang-sel", "bsd", "bintaro", "ciputat", "pamulang",
    "serpong", "ciledug", "karawaci", "alam sutera", "gading serpong", "curug",
    "cisauk", "legok", "pagedangan", "kelapa dua", "pondok aren",
    # Bekasi
    "bekasi", "cikarang", "tambun", "cibitung", "pondok gede", "jatiasih",
    "mustika jaya", "rawajitu", "pekayon", "summarecon bekasi", "galaxy",
    "jatibening", "dukuh zamrud", "harapan indah", "kranji", "bintara", "jatimulya",
    "kedaung",
    # Perbatasan
    "cibubur", "raffles hills"
]

LUAR_REGIONS = [
    "bandung", "surabaya", "semarang", "yogyakarta", "jogja", "bantul", "sleman",
    "kulon progo", "gunungkidul", "klaten", "solo", "surakarta", "malang", "cirebon",
    "tasikmalaya", "garut", "sukabumi", "cianjur", "serang", "cilegon", "pandeglang",
    "lebak", "medan", "padang", "pekanbaru", "palembang", "lampung", "aceh", "batam",
    "makassar", "banjarmasin", "samarinda", "balikpapan", "pontianak", "manado", "bali",
    "denpasar", "lombok", "mataram", "jember", "banyuwangi", "kediri", "cimahi",
    "purbalingga", "boyolali", "karanganyar", "jawa timur", "jatim", "jawa tengah", "jateng",
    # Jawa Timur
    "madiun", "ngawi", "magetan", "ponorogo", "pacitan", "trenggalek", "tulungagung", "blitar",
    "nganjuk", "jombang", "mojokerto", "sidoarjo", "gresik", "lamongan", "tuban", "bojonegoro",
    "lumajang", "probolinggo", "pasuruan", "situbondo", "bondowoso", "pamekasan", "sumenep",
    "bangkalan", "sampang", "madura",
    # Jawa Tengah & DIY
    "magelang", "temanggung", "wonosobo", "banjarnegara", "purwokerto", "banyumas", "cilacap",
    "kebumen", "purworejo", "kudus", "jepara", "pati", "rembang", "blora", "grobogan", "demak",
    "kendal", "batang", "pekalongan", "pemalang", "tegal", "brebes", "salatiga", "ungaran",
    "sragen", "wonogiri", "sukoharjo",
    # Jawa Barat (di luar Bodebek)
    "subang", "purwakarta", "karawang", "indramayu", "majalengka", "sumedang", "ciamis",
    "pangandaran", "kuningan kab", "kabupaten kuningan", "lembang", "soreang",
    # Luar Jawa
    "sumatera", "sumatra", "kalimantan", "sulawesi", "papua", "riau", "jambi", "bengkulu",
    "bangka", "belitung", "kupang", "ntt", "ntb", "jayapura", "ambon", "ternate", "kendari",
    "palu", "gorontalo", "tarakan", "bandar lampung", "bukittinggi", "pematangsiantar",
    "binjai", "dumai", "tanjung pinang", "tanjungpinang", "singkawang", "palangkaraya",
    "malaysia", "singapura", "brunei"
]

# frasa yang mengandung kata di LUAR_REGIONS tapi sebenarnya Jakarta
LUAR_SAFE_PHRASES = ["lebak bulus", "medan merdeka"]

# Bukti kuat kajian online (ada link/platform pertemuan)
HARD_ONLINE = [
    "zoom.us", "meeting id", "passcode", "link zoom", "via zoom", "live zoom",
    "zoom meeting", "google meet", "meet.google.com", "webinar"
]
# Penyebutan eksplisit bahwa acaranya online
SOFT_ONLINE = ["kajian online", "kajian daring", "secara online", "via online", "#kajianonline", "online via"]

# Lokasi fisik: kalau ada ini, kajian TIDAK boleh masuk online kecuali ada penyebutan eksplisit
PHYSICAL_RE = re.compile(
    r"masjid|mesjid|musholla|mushola|mushalla|gedung|(?<![a-z])jl\.?\s|(?<![a-z])jalan\s|lokasi|tempat\s*:|alamat"
    r"|ponpes|pondok|pesantren|ma'?had|markaz|islamic center|(?<![a-z])aula|kampus|universitas|sekolah"
    r"|hotel|ruko|perumahan|kompleks|komplek|maps\.app\.goo\.gl|goo\.gl/maps|google\.com/maps|g\.co/kgs"
)
# "Lokasi: Zoom" / "Tempat: Via Aplikasi Zoom" / "Platform: Live YouTube" bukan lokasi fisik
ONLINE_LOCATION_RE = re.compile(
    r"(?:lokasi|tempat|alamat|platform|media)\s*:\s*(?:[a-z]+\s+){0,3}?"
    r"(?:zoom|google meet|meet|online|daring|youtube|live streaming|streaming|telegram|whatsapp|instagram)"
)
# Bukti KUAT acara berlangsung di tempat fisik (alamat/jalan/peta/"Lokasi: ...").
# Nama masjid/pondok/ma'had saja TIDAK cukup (sering hanya afiliasi pemateri atau penyelenggara).
VENUE_RE = re.compile(
    r"(?<![a-z])jl\.?\s|(?<![a-z])jalan\s|alamat|(?:lokasi|tempat)\s*:"
    r"|maps\.app\.goo\.gl|goo\.gl/maps|google\.com/maps|g\.co/kgs"
)
OFFLINE_RE = re.compile(
    r"(?<![a-z])offline(?![a-z])|tatap muka|hadir langsung|datang langsung|hadir di masjid|hadirlah di masjid|datang ke masjid"
)
BAD_KEYWORDS = ["ayam goreng", "mbok berek", "tempat parkir", "denah lokasi"]

MONTH_NAMES_ID = {
    1: ["januari", "jan"],
    2: ["februari", "feb"],
    3: ["maret", "mar"],
    4: ["april", "apr"],
    5: ["mei"],
    6: ["juni", "jun"],
    7: ["juli", "jul"],
    8: ["agustus", "agu", "agt"],
    9: ["september", "sep"],
    10: ["oktober", "okt"],
    11: ["november", "nov"],
    12: ["desember", "des"]
}

# =====================================================================
# REGEX & HELPER TEKS
# =====================================================================
def _compile_terms(terms):
    ordered = sorted(set(terms), key=len, reverse=True)
    return re.compile(r"(?<![a-z0-9])(?:" + "|".join(re.escape(t) for t in ordered) + r")(?![a-z0-9])")

# word-boundary: "bali" tidak lagi cocok dengan "mubaligh", "serang" tidak cocok dengan "serangan", dst.
JABO_RE = _compile_terms(JABODETABEK_REGIONS)
LUAR_RE = _compile_terms(LUAR_REGIONS)

MONTH_TOKENS = {}
FULL_MONTHS = {}
for _num, _names in MONTH_NAMES_ID.items():
    for _n in _names:
        MONTH_TOKENS[_n] = _num
    FULL_MONTHS[_names[0]] = _num
MONTH_RE = "(?:" + "|".join(sorted(MONTH_TOKENS, key=len, reverse=True)) + ")"

DAY_LIST = r"\d{1,2}(?:\s*(?:-|–|—|&|,|/|s/d|s\.d\.?|sd|dan|sampai|hingga)\s*\d{1,2})*"
DATE_RE = re.compile(r"(?<![\d.:/])(" + DAY_LIST + r")\s*(" + MONTH_RE + r")(?![a-z])(?:\s*(\d{4}))?")
NUMERIC_DATE_RE = re.compile(r"(?<!\d)(\d{1,2})[/.\-](\d{1,2})[/.\-](20\d{2})(?!\d)")
HEADER_RE = re.compile(r"<<\s*(.*?)\s*>>")
# "Kab. Kuningan", "Kabupaten Madiun", dst. -> luar Jabodetabek, kecuali Bogor/Bekasi/Tangerang
KAB_RE = re.compile(r"(?<![a-z])kab(?:upaten)?\.?\s+([a-z]+)")
KAB_OK = {"bogor", "bekasi", "tangerang"}
# hashtag, @handle, link tidak boleh dihitung sebagai bukti wilayah (mis. #KajianSunnahJakarta)
NOISE_RE = re.compile(r"(?:[#@]\S+|https?://\S+|t\.me/\S+|www\.\S+)")

HARI_RE = {
    0: re.compile(r"(?<![a-z])senin(?![a-z])"),
    1: re.compile(r"(?<![a-z])selasa(?![a-z])"),
    2: re.compile(r"(?<![a-z])rabu(?![a-z])"),
    3: re.compile(r"(?<![a-z])kamis(?![a-z])"),
    4: re.compile(r"(?<![a-z])jum['`]?at(?![a-z])"),
    5: re.compile(r"(?<![a-z])sabtu(?![a-z])"),
    6: re.compile(r"(?<![a-z])(?:ahad|minggu)(?![a-z])"),  # 'minggu' hanya dipakai utk deteksi hari Ahad
}
HARI_RE_STRICT_OTHER = dict(HARI_RE)
HARI_RE_STRICT_OTHER[6] = re.compile(r"(?<![a-z])ahad(?![a-z])")  # sbg "hari lain", 'minggu' DIABAIKAN (bisa berarti "pekan")


def norm_text(text):
    t = (text or "").lower()
    t = t.replace("&lt;", "<").replace("&gt;", ">").replace("’", "'").replace("`", "'")
    return re.sub(r"\s+", " ", t).strip()


# =====================================================================
# GAMBAR
# =====================================================================
def is_map_image(img):
    """Deteksi screenshot peta (sangat terang & hampir polos). Dibuat jauh lebih ketat
    supaya poster berlatar putih/krem tidak ikut terbuang."""
    try:
        gray = img.convert("RGB").resize((128, 128)).convert("L")
        stat = ImageStat.Stat(gray)
        if stat.mean[0] > 225 and stat.stddev[0] < 25:
            return True
    except Exception:
        pass
    return False


def dhash(img, size=16):
    g = img.convert("L").resize((size + 1, size), Image.LANCZOS)
    px = list(g.getdata())
    bits = 0
    for row in range(size):
        for col in range(size):
            i = row * (size + 1) + col
            bits = (bits << 1) | (1 if px[i] > px[i + 1] else 0)
    return bits


def apply_center_watermark(img):
    base = img.convert("RGBA")
    w, h = base.size
    overlay = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)

    font_size = max(26, int(w * 0.045))
    try:
        font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", font_size)
    except Exception:
        font = ImageFont.load_default()

    text1 = "Kajian Sunnah Jakarta"
    text2 = "t.me/KajianSunnahJakarta"

    bbox1 = draw.textbbox((0, 0), text1, font=font)
    bbox2 = draw.textbbox((0, 0), text2, font=font)
    tw1, th1 = bbox1[2] - bbox1[0], bbox1[3] - bbox1[1]
    tw2, th2 = bbox2[2] - bbox2[0], bbox2[3] - bbox2[1]

    line_spacing = int(font_size * 0.3)
    total_h = th1 + th2 + line_spacing
    start_y = (h - total_h) // 2

    alpha_text = 51
    alpha_shadow = 30
    shadow_offset = max(2, int(font_size * 0.05))

    x1 = (w - tw1) // 2
    draw.text((x1 + shadow_offset, start_y + shadow_offset), text1, font=font, fill=(0, 0, 0, alpha_shadow))
    draw.text((x1, start_y), text1, font=font, fill=(255, 255, 255, alpha_text))

    y2 = start_y + th1 + line_spacing
    x2 = (w - tw2) // 2
    draw.text((x2 + shadow_offset, y2 + shadow_offset), text2, font=font, fill=(0, 0, 0, alpha_shadow))
    draw.text((x2, y2), text2, font=font, fill=(255, 255, 255, alpha_text))

    watermarked = Image.alpha_composite(base, overlay)
    return watermarked.convert("RGB")


def encode_jpeg(img):
    """Selalu di bawah batas 10MB foto Telegram."""
    buf = BytesIO()
    for q in (95, 90, 85, 75):
        buf = BytesIO()
        img.save(buf, format="JPEG", quality=q, subsampling=0 if q >= 90 else 2, optimize=True)
        if buf.tell() <= 9 * 1024 * 1024:
            break
    return buf.getvalue()


def encode_output(img):
    """PNG (lossless) kalau muat <=9MB supaya hanya ada SATU kali kompresi (oleh Telegram).
    Kalau terlalu besar, JPEG q95 4:4:4."""
    buf = BytesIO()
    img.save(buf, format="PNG", optimize=False, compress_level=6)
    if buf.tell() <= PNG_MAX_BYTES:
        return buf.getvalue(), "png", "image/png"
    return encode_jpeg(img), "jpg", "image/jpeg"


def generate_plain_cover_image(masehi, hijri, now):
    w, h = 1080, 1350
    img = Image.new("RGB", (w, h), color=(18, 18, 18))
    draw = ImageDraw.Draw(img)

    try:
        font_sub = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 36)
        font_main = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 66)
        font_hijri = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 44)
        font_foot = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 32)
    except Exception:
        font_sub = font_main = font_hijri = font_foot = ImageFont.load_default()

    text_sub = "J A D W A L   K A J I A N   S U N N A H"

    hari_names = ["SENIN", "SELASA", "RABU", "KAMIS", "JUMAT", "SABTU", "AHAD"]
    hari_ini = hari_names[now.weekday()]

    masehi_clean = masehi.replace(" Masehi", "").strip()
    parts = masehi_clean.split("/")
    if len(parts) == 3:
        bulan_names = ["", "JANUARI", "FEBRUARI", "MARET", "APRIL", "MEI", "JUNI", "JULI", "AGUSTUS", "SEPTEMBER", "OKTOBER", "NOVEMBER", "DESEMBER"]
        b_idx = int(parts[1])
        text_main = f"{hari_ini}, {parts[0]} {bulan_names[b_idx]} {parts[2]}"
    else:
        text_main = f"{hari_ini}, {masehi_clean}"

    text_hijri = hijri.replace(" Hijriah", " H").strip()
    text_foot = "@kajian_sunnah_jakarta"

    bbox_sub = draw.textbbox((0, 0), text_sub, font=font_sub)
    bbox_main = draw.textbbox((0, 0), text_main, font=font_main)
    bbox_hijri = draw.textbbox((0, 0), text_hijri, font=font_hijri)

    h_sub = bbox_sub[3] - bbox_sub[1]
    h_main = bbox_main[3] - bbox_main[1]
    h_hijri = bbox_hijri[3] - bbox_hijri[1]

    spacing1 = 50
    spacing2 = 40
    total_h = h_sub + spacing1 + h_main + spacing2 + h_hijri
    start_y = (h - total_h) // 2

    w_sub = bbox_sub[2] - bbox_sub[0]
    draw.text(((w - w_sub) // 2, start_y), text_sub, font=font_sub, fill=(200, 200, 200))

    w_main = bbox_main[2] - bbox_main[0]
    draw.text(((w - w_main) // 2, start_y + h_sub + spacing1), text_main, font=font_main, fill=(255, 255, 255))

    w_hijri = bbox_hijri[2] - bbox_hijri[0]
    draw.text(((w - w_hijri) // 2, start_y + h_sub + spacing1 + h_main + spacing2), text_hijri, font=font_hijri, fill=(218, 185, 120))

    bbox_foot = draw.textbbox((0, 0), text_foot, font=font_foot)
    w_foot = bbox_foot[2] - bbox_foot[0]
    draw.text(((w - w_foot) // 2, h - 120), text_foot, font=font_foot, fill=(120, 120, 120))

    out_io = BytesIO()
    img.save(out_io, format="JPEG", quality=95, subsampling=0, optimize=True)
    return out_io.getvalue()


def upload_temp_image(img_bytes):
    try:
        res = requests.post("https://tmpfiles.org/api/v1/upload", files={"file": ("cover.jpg", img_bytes, "image/jpeg")}, timeout=15)
        if res.status_code == 200:
            raw_url = res.json().get("data", {}).get("url")
            if raw_url:
                dl_url = raw_url.replace("tmpfiles.org/", "tmpfiles.org/dl/")
                return dl_url
    except Exception:
        pass

    try:
        res = requests.post("https://envs.sh", files={"file": ("cover.jpg", img_bytes, "image/jpeg")}, timeout=15)
        if res.status_code == 200 and res.text.strip().startswith("http"):
            return res.text.strip()
    except Exception:
        pass

    return None


# =====================================================================
# TANGGAL
# =====================================================================
def parse_iso_wib(post_time_iso):
    if not post_time_iso:
        return None
    try:
        clean_iso = post_time_iso.replace("Z", "+00:00")
        return datetime.datetime.fromisoformat(clean_iso).astimezone(WIB)
    except Exception:
        return None


def _expand_days(group):
    g = group.lower()
    nums = [int(x) for x in re.findall(r"\d{1,2}", g)]
    if len(nums) == 2 and re.search(r"(?:-|–|—|s/d|s\.d|sd|sampai|hingga)", g) and nums[0] < nums[1]:
        return set(range(nums[0], nums[1] + 1))
    return set(nums)


def analyze_caption_date(caption, now):
    """Return: 'date_today' | 'day_today' | 'other' | 'neutral'"""
    c = norm_text(caption)

    # 1. tanggal eksplisit (7 November, 7-8 Nov, 07/11/2026, ...)
    dates = []
    for m in DATE_RE.finditer(c):
        month = MONTH_TOKENS[m.group(2)]
        year = int(m.group(3)) if m.group(3) and int(m.group(3)) >= 2000 else None
        for d in _expand_days(m.group(1)):
            dates.append((d, month, year))
    for m in NUMERIC_DATE_RE.finditer(c):
        d, mo, y = int(m.group(1)), int(m.group(2)), int(m.group(3))
        if 1 <= d <= 31 and 1 <= mo <= 12:
            dates.append((d, mo, y))

    if dates:
        for d, mo, y in dates:
            if d == now.day and mo == now.month and (y is None or y == now.year):
                return "date_today"
        return "other"

    # 2. tahun lampau
    for y in range(2020, now.year):
        if re.search(rf"(?<!\d){y}(?!\d)", c):
            return "other"

    # 3. bulan lain disebut tanpa tanggal (hanya nama lengkap, supaya tidak salah tangkap singkatan)
    mentioned = {num for name, num in FULL_MONTHS.items() if re.search(rf"(?<![a-z]){name}(?![a-z])", c)}
    if mentioned and now.month not in mentioned:
        return "other"

    # 4. nama hari
    idx = now.weekday()
    if HARI_RE[idx].search(c):
        return "day_today"
    for i in range(7):
        if i != idx and HARI_RE_STRICT_OTHER[i].search(c):
            return "other"

    return "neutral"


def caption_is_for_today(post_dt, caption, now):
    status = analyze_caption_date(caption, now)
    if status == "other":
        return False

    age = 0
    if post_dt:
        age = max(0, (now.date() - post_dt.date()).days)

    if status == "date_today":
        return age <= DATE_LOOKBACK_DAYS
    if status == "day_today":
        return age <= WEEKDAY_LOOKBACK_DAYS

    # neutral: tidak ada info tanggal di caption
    if age == 0:
        return True
    if age == 1:
        return post_dt is not None and post_dt.hour >= 12
    return False


def get_dates():
    now_tz = datetime.timezone(datetime.timedelta(hours=7))
    now_dt = datetime.datetime.now(now_tz)
    masehi_str = now_dt.strftime("%d/%m/%Y") + " Masehi"

    anchor_greg = datetime.date(2026, 10, 31)
    anchor_hijri_day = 20
    anchor_hijri_month = 5
    anchor_hijri_year = 1448

    delta_days = (now_dt.date() - anchor_greg).days
    cur_d = anchor_hijri_day + delta_days
    cur_m = anchor_hijri_month
    cur_y = anchor_hijri_year

    month_lengths = {1: 30, 2: 29, 3: 30, 4: 29, 5: 30, 6: 29, 7: 30, 8: 29, 9: 30, 10: 29, 11: 30, 12: 29}

    while cur_d > month_lengths.get(cur_m, 30):
        cur_d -= month_lengths.get(cur_m, 30)
        cur_m += 1
        if cur_m > 12:
            cur_m = 1
            cur_y += 1

    while cur_d < 1:
        cur_m -= 1
        if cur_m < 1:
            cur_m = 12
            cur_y -= 1
        cur_d += month_lengths.get(cur_m, 30)

    hijri_str = f"{cur_d:02d}/{cur_m:02d}/{cur_y} Hijriah"
    return masehi_str, hijri_str


# =====================================================================
# KLASIFIKASI OFFLINE / ONLINE
# =====================================================================
def classify_kajian_category(caption, return_reason=False):
    def out(cat, why):
        return (cat, why) if return_reason else cat

    c = norm_text(caption)

    header_m = HEADER_RE.search(c)
    header = header_m.group(1) if header_m else ""

    # Header eksplisit << ONLINE >>
    if header and re.search(r"(?<![a-z])online(?![a-z])", header):
        return out("online", "header ONLINE")

    c_loc = ONLINE_LOCATION_RE.sub(" ", c)       # buang "Lokasi: Zoom" dkk
    c_luar = c_loc
    for phrase in LUAR_SAFE_PHRASES:
        c_luar = c_luar.replace(phrase, " ")

    header_jabo = bool(header and JABO_RE.search(header))
    kab_luar = any(m.group(1) not in KAB_OK for m in KAB_RE.finditer(c_luar))
    has_luar = (not header_jabo) and (bool(LUAR_RE.search(c_luar)) or kab_luar)
    c_jabo = NOISE_RE.sub(" ", c)
    has_jabo = header_jabo or bool(JABO_RE.search(c_jabo))
    has_physical = bool(PHYSICAL_RE.search(c_loc))   # longgar (masjid, pondok, dll)
    venue = bool(VENUE_RE.search(c_loc))             # ketat (alamat/jalan/peta/lokasi:)
    offline_word = bool(OFFLINE_RE.search(c))

    hard = any(k in c for k in HARD_ONLINE)
    soft = any(k in c for k in SOFT_ONLINE)
    weak = bool(re.search(r"(?<![a-z])online(?![a-z])", c))

    # Daerah luar Jabodetabek: hanya lolos sebagai online jika murni link meeting tanpa alamat fisik
    if has_luar and (venue or not hard):
        return out("ignore", "daerah luar Jabodetabek")

    # ONLINE: ada bukti online, TANPA kata offline dan TANPA alamat/lokasi fisik
    if not offline_word and not venue:
        if soft:
            return out("online", "frasa 'kajian online'/'secara online'")
        if hard:
            return out("online", "link/platform meeting (zoom/meet/dll)")
        if weak and not has_physical:
            return out("online", "kata 'online' tanpa lokasi fisik")

    # OFFLINE: wajib wilayah Jabodetabek
    if has_jabo:
        return out("offline", "wilayah Jabodetabek")
    if ACCEPT_UNKNOWN_REGION and has_physical:
        return out("offline", "lokasi fisik tanpa kota")

    return out("ignore", "bukan online & wilayah tidak dikenali")


# =====================================================================
# SCRAPING TELEGRAM
# =====================================================================
def http_get(url, headers, retries=3, timeout=20):
    for attempt in range(retries):
        try:
            r = requests.get(url, headers=headers, timeout=timeout)
            if r.status_code == 200:
                return r.text
            if r.status_code == 429:
                time.sleep(5 * (attempt + 1))
        except Exception as e:
            print(f"[WARN] GET {url} gagal (percobaan {attempt + 1}): {e}")
        time.sleep(1 + attempt)
    return None


def parse_message_chunk(chunk):
    id_m = re.search(r'data-post="[^"/]+/(\d+)"', chunk)
    if not id_m:
        return None
    msg_id = int(id_m.group(1))

    time_m = re.search(r'<time[^>]*datetime="([^"]+)"', chunk)
    dt = parse_iso_wib(time_m.group(1)) if time_m else None

    # buang avatar channel supaya tidak dianggap foto
    clean = re.sub(r'<div class="tgme_widget_message_user">.*?</div>', "", chunk, flags=re.DOTALL)

    text = ""
    text_m = re.search(r'<div class="tgme_widget_message_text js-message_text[^"]*"[^>]*>(.*?)</div>', clean, re.DOTALL)
    if not text_m:
        text_m = re.search(r'<div class="tgme_widget_message_text(?![^"]*reply)[^"]*"[^>]*>(.*?)</div>', clean, re.DOTALL)
    if text_m:
        raw = re.sub(r"<br\s*/?>", "\n", text_m.group(1))
        text = html.unescape(re.sub(r"<[^>]+>", " ", raw)).strip()

    photos = []
    for tag in re.findall(r"<a[^>]*tgme_widget_message_photo_wrap[^>]*>", clean):
        u = re.search(r"background-image:url\('([^']+)'\)", tag)
        if u and u.group(1) not in photos:
            photos.append(u.group(1))

    return {
        "id": msg_id,
        "dt": dt,
        "text": text,
        "photos": photos,
        "grouped": "tgme_widget_message_grouped" in chunk,
        "caption": "",
    }


def fetch_source_messages(source, headers, cutoff_date):
    url = f"https://t.me/s/{source}"
    msgs = {}
    started = time.time()

    for page in range(MAX_PAGES_PER_SOURCE):
        if time.time() - started > FETCH_TIME_BUDGET:
            print(f"[WARN] @{source}: batas waktu baca feed tercapai di halaman {page}")
            break
        html_content = http_get(url, headers)
        if not html_content:
            print(f"[ERROR] Gagal membuka {url}")
            break

        chunks = re.split(r'(?=<div class="tgme_widget_message_wrap)', html_content)
        page_msgs = []
        for ch in chunks:
            if not ch.startswith('<div class="tgme_widget_message_wrap'):
                continue
            pm = parse_message_chunk(ch)
            if pm:
                page_msgs.append(pm)

        if not page_msgs:
            break

        for pm in page_msgs:
            msgs[pm["id"]] = pm

        min_id = min(pm["id"] for pm in page_msgs)
        dts = [pm["dt"] for pm in page_msgs if pm["dt"]]
        if dts and min(dts).date() < cutoff_date:
            break
        if min_id <= 1:
            break

        url = f"https://t.me/s/{source}?before={min_id}"
        time.sleep(0.3)

    print(f"[INFO] @{source}: {len(msgs)} pesan dibaca")
    return list(msgs.values())


def assign_captions(msgs):
    """Album Telegram = beberapa pesan berurutan; caption hanya ada di salah satunya
    (pertama ATAU terakhir). Caption dibagikan ke seluruh foto dalam album yang sama."""
    msgs = sorted(msgs, key=lambda m: m["id"])

    # pesan anak album sering tanpa <time>; pinjam dari pesan sebelumnya
    for i, m in enumerate(msgs):
        if m["dt"] is None and i > 0 and msgs[i - 1]["dt"] and m["grouped"]:
            m["dt"] = msgs[i - 1]["dt"]

    runs, cur = [], []
    for m in msgs:
        if m["grouped"] and cur and cur[-1]["grouped"] and m["id"] == cur[-1]["id"] + 1:
            cur.append(m)
        else:
            if cur:
                runs.append(cur)
            cur = [m]
    if cur:
        runs.append(cur)

    for run in runs:
        if len(run) == 1 and not run[0]["grouped"]:
            run[0]["caption"] = run[0]["text"]
            continue

        current = ""
        if run[0]["text"]:  # caption di pesan pertama album
            for m in run:
                if m["text"]:
                    current = m["text"]
                m["caption"] = current
        else:               # caption di pesan terakhir album
            for m in reversed(run):
                if m["text"]:
                    current = m["text"]
                m["caption"] = current

    return msgs


def fetch_telegram_posters(now, seen_urls):
    headers = {"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36"}
    cutoff = now.date() - datetime.timedelta(days=DATE_LOOKBACK_DAYS)
    raw_offline, raw_online = [], []

    for source in SOURCES_TELEGRAM:
        print(f"[INFO] Membaca feed Telegram @{source}...")
        stats = Counter()
        logged_online = set()

        msgs = fetch_source_messages(source, headers, cutoff)
        msgs = assign_captions(msgs)

        for m in msgs:
            photos = m["photos"]
            if not photos:
                continue
            n = len(photos)
            caption = m["caption"]

            if not caption:
                stats["tanpa_caption"] += n
                continue
            if any(bad in caption.lower() for bad in BAD_KEYWORDS):
                stats["kata_terlarang"] += n
                continue
            if not caption_is_for_today(m["dt"], caption, now):
                stats["bukan_hari_ini"] += n
                continue

            kategori, why = classify_kajian_category(caption, return_reason=True)
            if kategori == "ignore" and caption not in logged_online and len(logged_online) < 60:
                low = caption.lower()
                if "online" in low or "zoom" in low or "daring" in low:
                    logged_online.add(caption)
                    print(f"[ONLINE-DITOLAK] ({why}) {caption[:110]!r}")
            if kategori == "online" and caption not in logged_online:
                logged_online.add(caption)
                print(f"[ONLINE] ({why}) {caption[:90]!r}")
            if kategori == "ignore":
                stats["region_ditolak"] += n
                continue

            for p_url in photos:
                if p_url in seen_urls:
                    stats["url_duplikat"] += 1
                    continue
                seen_urls.add(p_url)
                if kategori == "offline":
                    raw_offline.append((p_url, caption))
                    stats["lolos_offline"] += 1
                else:
                    raw_online.append((p_url, caption))
                    stats["lolos_online"] += 1

        print(f"[STATS] @{source}: {dict(stats)}")

    return raw_offline, raw_online


# =====================================================================
# DOWNLOAD, FILTER, DEDUP
# =====================================================================
def fetch_image_bytes(p_url):
    for attempt in range(3):
        try:
            resp = requests.get(p_url, timeout=20)
            if resp.status_code == 200 and resp.content:
                return resp.content
        except Exception:
            pass
        time.sleep(1 + attempt)
    return None


def download_filter_and_deduplicate(photo_tuples, seen):
    """seen = {'md5': set(), 'dhash': list}  (dibagi antara offline & online)"""
    unique_photos = []
    stats = Counter()

    with ThreadPoolExecutor(max_workers=DOWNLOAD_WORKERS) as ex:
        contents = list(ex.map(lambda t: fetch_image_bytes(t[0]), photo_tuples))

    for (p_url, caption), content in zip(photo_tuples, contents):
        if len(unique_photos) >= MAX_POSTERS:
            break
        if not content:
            stats["gagal_download"] += 1
            continue
        try:
            img = Image.open(BytesIO(content))
            img.load()
            w, h = img.size

            if w < MIN_SIDE and h < MIN_SIDE:
                stats["terlalu_kecil"] += 1
                continue
            if w > h * MAX_ASPECT:
                stats["banner_lebar"] += 1
                continue
            if is_map_image(img):
                stats["peta"] += 1
                print(f"[FILTER SKIP] Gambar peta diabaikan: {caption[:30]!r}")
                continue

            md5 = hashlib.md5(content).hexdigest()
            if md5 in seen["md5"]:
                stats["duplikat_md5"] += 1
                continue

            dh = dhash(img)
            if any(bin(dh ^ other).count("1") <= DHASH_MAX_DIST for other in seen["dhash"]):
                stats["duplikat_mirip"] += 1
                continue

            seen["md5"].add(md5)
            seen["dhash"].append(dh)

            if max(img.size) > 2560:
                img.thumbnail((2560, 2560), Image.LANCZOS)
            elif max(img.size) < TARGET_MIN_LONG_SIDE:
                scale = TARGET_MIN_LONG_SIDE / max(img.size)
                img = img.convert("RGB").resize(
                    (round(img.size[0] * scale), round(img.size[1] * scale)), Image.LANCZOS)

            data, ext, mime = encode_output(apply_center_watermark(img))
            unique_photos.append((data, caption, p_url, ext, mime))
            stats["lolos"] += 1
        except Exception as e:
            stats["error_proses"] += 1
            print(f"[WARN] Gagal proses poster: {e}")

    print(f"[STATS] Filter gambar: {dict(stats)}")
    return unique_photos


# =====================================================================
# KIRIM KE TELEGRAM
# =====================================================================
def _tg_request(method, data=None, files=None, timeout=120, retries=4):
    url = f"https://api.telegram.org/bot{BOT_TOKEN}/{method}"
    for attempt in range(1, retries + 1):
        try:
            r = requests.post(url, data=data, files=files, timeout=timeout)
            if r.status_code == 200:
                return True
            if r.status_code == 429:
                wait = 5
                try:
                    wait = int(r.json().get("parameters", {}).get("retry_after", 5))
                except Exception:
                    pass
                print(f"[RATE LIMIT] Telegram minta tunggu {wait}s ({method})")
                time.sleep(wait + 1)
                continue
            print(f"[ERROR] Telegram {method}: {r.status_code} - {r.text[:300]}")
        except Exception as e:
            print(f"[ERROR] Telegram {method} percobaan {attempt}: {e}")
        time.sleep(3 * attempt)
    return False


def send_message(text):
    return _tg_request("sendMessage", data={
        "chat_id": CHANNEL_ID,
        "text": text,
        "disable_web_page_preview": "true"
    }, timeout=30)


def plan_chunks(items, size=10):
    """sendMediaGroup wajib 2-10 item. Jangan sisakan chunk berisi 1 foto."""
    chunks = [items[i:i + size] for i in range(0, len(items), size)]
    if len(chunks) > 1 and len(chunks[-1]) == 1:
        chunks[-1].insert(0, chunks[-2].pop())
    return chunks


def _send_single(item):
    field, method = ("document", "sendDocument") if SEND_AS_DOCUMENT else ("photo", "sendPhoto")
    return _tg_request(method, data={"chat_id": CHANNEL_ID},
                       files={field: (f"poster.{item[3]}", item[0], item[4])}, retries=3)


def send_albums_from_bytes(photo_items, category_name="Offline"):
    if not photo_items:
        return

    media_type = "document" if SEND_AS_DOCUMENT else "photo"
    chunks = plan_chunks(photo_items)
    sent, failed = 0, 0

    for idx, chunk in enumerate(chunks, 1):
        if len(chunk) == 1:
            ok = _send_single(chunk[0])
        else:
            files, media = {}, []
            for i, item in enumerate(chunk):
                field = f"file_{i}"
                files[field] = (f"{field}.{item[3]}", item[0], item[4])
                media.append({"type": media_type, "media": f"attach://{field}"})
            ok = _tg_request("sendMediaGroup", data={"chat_id": CHANNEL_ID, "media": json.dumps(media)}, files=files)

            if not ok:
                print(f"[FALLBACK] Album {category_name} #{idx} gagal, kirim satu per satu...")
                ok_count = 0
                for item in chunk:
                    if _send_single(item):
                        ok_count += 1
                    time.sleep(2)
                sent += ok_count
                failed += len(chunk) - ok_count
                if idx < len(chunks):
                    time.sleep(4)
                continue

        if ok:
            sent += len(chunk)
            print(f"[SUCCESS] Album {category_name} #{idx} ({len(chunk)} poster) terkirim.")
        else:
            failed += len(chunk)

        if idx < len(chunks):
            time.sleep(4)

    print(f"[RINGKAS] {category_name}: terkirim {sent}, gagal {failed} dari {len(photo_items)} poster")


# =====================================================================
# INSTAGRAM VIA BUFFER
# =====================================================================
def post_to_buffer_instagram(buffer_token, photo_url, caption_text):
    if not buffer_token:
        print("[BUFFER] BUFFER_ACCESS_TOKEN kosong, lewati Instagram.")
        return False

    headers = {
        "Authorization": f"Bearer {buffer_token}",
        "Content-Type": "application/json"
    }

    try:
        q_acc = "query { account { organizations { id name } } }"
        r_acc = requests.post("https://api.buffer.com", headers=headers, json={"query": q_acc}, timeout=15)
        res_acc = r_acc.json()

        if r_acc.status_code != 200 or not res_acc.get("data") or not res_acc["data"].get("account"):
            print(f"[BUFFER] Gagal mengambil account Buffer. Respon API: {r_acc.text}")
            return False

        orgs = res_acc["data"]["account"].get("organizations", [])
        if not orgs:
            print("[BUFFER] Tidak ditemukan organisasi di akun Buffer.")
            return False

        org_id = orgs[0]["id"]

        q_ch = f"""
        query {{
          channels(input: {{ organizationId: "{org_id}" }}) {{
            id
            name
            service
          }}
        }}
        """
        r_ch = requests.post("https://api.buffer.com", headers=headers, json={"query": q_ch}, timeout=15)
        res_ch = r_ch.json()
        channels = res_ch.get("data", {}).get("channels", []) if res_ch.get("data") else []

        ig_channel_id = None
        for ch in channels:
            if ch.get("service") == "instagram":
                ig_channel_id = ch.get("id")
                print(f"[BUFFER] Channel Instagram ditemukan: {ch.get('name')} (ID: {ig_channel_id})")
                break

        if not ig_channel_id:
            print(f"[BUFFER] Channel Instagram tidak ditemukan di organisasi ini. Channels: {channels}")
            return False

        escaped_caption = json.dumps(caption_text)
        escaped_photo_url = json.dumps(photo_url)

        m_post = f"""
        mutation {{
          createPost(
            input: {{
              channelId: "{ig_channel_id}"
              text: {escaped_caption}
              schedulingType: automatic
              mode: shareNow
              assets: [
                {{
                  image: {{
                    url: {escaped_photo_url}
                  }}
                }}
              ]
            }}
          ) {{
            ... on PostActionSuccess {{
              post {{
                id
                status
              }}
            }}
            ... on MutationError {{
              message
            }}
          }}
        }}
        """
        r_post = requests.post("https://api.buffer.com", headers=headers, json={"query": m_post}, timeout=25)
        res_data = r_post.json()

        if res_data.get("data", {}).get("createPost", {}).get("post"):
            pid = res_data["data"]["createPost"]["post"]["id"]
            print(f"[BUFFER SUCCESS] Berhasil memposting ke Instagram via Buffer! Post ID: {pid}")
            return True
        elif res_data.get("data", {}).get("createPost", {}).get("message"):
            print(f"[BUFFER ERROR] MutationError: {res_data['data']['createPost']['message']}")
        else:
            print(f"[BUFFER WARN] Response: {res_data}")

    except Exception as e:
        print(f"[BUFFER ERROR] Exception: {e}")

    return False


# =====================================================================
# JOB HARIAN
# =====================================================================
def run_daily_job():
    print("=== MEMULAI UPDATE HARIAN KAJIAN (TELEGRAM + INSTAGRAM OPSI B) ===")
    if not BOT_TOKEN:
        raise SystemExit("TELEGRAM_BOT_TOKEN belum di-set.")

    T0 = time.time()
    now = datetime.datetime.now(WIB)
    masehi, hijri = get_dates()

    seen_urls = set()
    seen = {"md5": set(), "dhash": []}

    tele_offline, tele_online = fetch_telegram_posters(now, seen_urls)
    print(f"[TIME] baca feed selesai: {time.time() - T0:.0f}s")
    print(f"[INFO] Kandidat sebelum filter gambar -> offline: {len(tele_offline)}, online: {len(tele_online)}")

    # 1. KAJIAN OFFLINE
    unique_offline = download_filter_and_deduplicate(tele_offline, seen)
    print(f"Total Poster Offline HD: {len(unique_offline)}  [TIME] {time.time() - T0:.0f}s")

    if unique_offline:
        judul_offline = "Kajian Offline & Khutbah Jumat" if now.weekday() == 4 else "Kajian Offline"
        send_message(f"{judul_offline}\n{masehi}\n{hijri}")
        send_albums_from_bytes(unique_offline, category_name="Offline")
        print(f"[TIME] kirim offline selesai: {time.time() - T0:.0f}s")

    # 2. KAJIAN ONLINE
    unique_online = download_filter_and_deduplicate(tele_online, seen)
    print(f"Total Poster Online HD: {len(unique_online)}  [TIME] {time.time() - T0:.0f}s")

    if unique_online:
        send_message(f"Kajian Online\n{masehi}\n{hijri}")
        send_albums_from_bytes(unique_online, category_name="Online")

    # 3. INSTAGRAM (OPSI B)
    if BUFFER_ACCESS_TOKEN:
        print("[INFO] Menyiapkan Cover Tanggal Minimalis untuk Instagram (Opsi B)...")
        cover_bytes = generate_plain_cover_image(masehi, hijri, now)
        cover_url = upload_temp_image(cover_bytes)

        ig_caption = (
            f"Bismillah, Jadwal Kajian Sunnah Jabodetabek Hari Ini\n"
            f"📅 {masehi} | {hijri}\n\n"
            "Simak jadwal kajian harian lengkap se-Jabodetabek melalui:\n"
            "📲 Telegram: t.me/KajianSunnahJakarta\n"
            "💬 WhatsApp: https://whatsapp.com/channel/0029VantDce89inqachmzE3T\n\n"
            "#kajiansunnah #kajianjakarta #kajianjabodetabek #infokajian #kajiansunnahjakarta #dakwahsunnah #jakartamengaji"
        )

        if cover_url:
            print(f"[INFO] Mengirim cover tanggal ke Instagram Buffer: {cover_url}")
            post_to_buffer_instagram(BUFFER_ACCESS_TOKEN, cover_url, ig_caption)
        elif unique_offline:
            print("[INFO] Cover upload gagal, menggunakan poster kajian offline pertama sebagai cadangan...")
            post_to_buffer_instagram(BUFFER_ACCESS_TOKEN, unique_offline[0][2], ig_caption)
        elif unique_online:
            print("[INFO] Menggunakan poster kajian online pertama sebagai cadangan...")
            post_to_buffer_instagram(BUFFER_ACCESS_TOKEN, unique_online[0][2], ig_caption)

    print("=== SELESAI UPDATE HARIAN ===")


if __name__ == "__main__":
    run_daily_job()
