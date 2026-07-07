import time
import sys
import re
from datetime import datetime, timedelta
from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.chrome.service import Service
from selenium.webdriver.chrome.options import Options
from webdriver_manager.chrome import ChromeDriverManager
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from selenium.common.exceptions import TimeoutException
from selenium.common.exceptions import WebDriverException

# ---------- MODO DE ESTRATEGIA ----------
#STRATEGY_MODE = "EARLY_HEDGE"
STRATEGY_MODE = "LATE_ENTRY"

# ---------- ESTRATEGIA LATE ENTRY ----------
LATE_ENTRY_THRESHOLD = 101     # precio mínimo (95¢)
LATE_ENTRY_AMOUNT = 2          # cantidad a comprar
LATE_ENTRY_START_MINUTE = 1 # No comprar en los primerox X minutos
NO_BUY_LAST_SECONDS = 30  # No comprar en los últimos X segundos
PREPARE_THRESHOLD = 0.51   #preparar compra a partir de aquí (70¢) - YA NO SE USA

# ---------- STOP LOSS ----------
STOP_LOSS_PRICE = -1

# ---------- CONFIGURACIÓN ----------
TRADE_WINDOW_MINUTES = 15  # Ventana de compra inicial en minutos
INITIAL_TRADE_WINDOW_MINUTES = 15  # ⬅️ solo para la PRIMERA compra
BUY_THRESHOLD = 0.48
TARGET_PROFIT = 0.01
INITIAL_INVESTMENT = 50
POLL_INTERVAL = 0.5
USE_REAL_FUNDS = True  # poner False si operas en demo

MIN_REAL_PRICE = 0.01
MAX_REAL_PRICE = 0.99

SCREAM_COOLDOWN_SECONDS = 1
SCREAM_MAX_RETRIES = 5
SCREAM_RETRY_DELAY = 0.1  # segundos entre intentos

# 🔧 FIX: Ya no necesitamos MIN_TRADES_BEFORE_LOCK
# Ahora bloqueamos inmediatamente después del primer trade
MAX_SCREAM_TRADES_PER_SIDE = 3

# ---------- CONFIRMACIÓN ENTRE TRADES ----------
# El primer trade siempre se ejecuta (explorador).
# Los trades 2 y 3 solo se ejecutan si el precio del lado comprado
# subió al menos CONFIRMATION_THRESHOLD desde el precio del primer trade.
# Validado: +3.44$ de mejora sobre 24 sesiones (0 ganadores bloqueados).
CONFIRMATION_THRESHOLD = 0.15

# ---------- 🆕 DETECCIÓN DE CONGELAMIENTO ----------
FREEZE_DETECTION_ENABLED = True
FREEZE_THRESHOLD_READS = 10  # Si UP y DOWN no cambian durante 10 lecturas consecutivas → congelado
FREEZE_REFRESH_THRESHOLD = 15  # Si congelado por 15 lecturas → refrescar página
FREEZE_AFTER_SCREAM_SKIP = True  # Si detecta SCREAM después de congelamiento → ignorarlo

#VALORES ADAPTATIVOS
MIN_SCORE_TO_BUY = 0.3
SCREAM_SCORE_DIFF_THRESHOLD = 0.15
MAX_BUY_PRICE = 0.6  # no comprar nada por encima de este precio

# ---------- SCREAM DIRECTION ----------
SCREAM_MODE = "FOLLOW"   # "FOLLOW" = seguir el scream | "FADE" = ir en contra

retry_after_fail = False

# Nuevos XPaths robustos
XPATH_BUTTON_UP = "//button[.//span[contains(text(),'Up')]]"
XPATH_BUTTON_DOWN = "//button[.//span[contains(text(),'Down')]]"
XPATH_PRICE_INSIDE_BUTTON = ".//p[2]//span"

# ---------- XPATHS PARA TRADING REAL ----------
XPATH_AMOUNT_INPUT = "//input[@id='market-order-amount-input']"
XPATH_TRADE_BUTTON = "//button[contains(@class,'trading-button') and @data-color='blue']"

# ---------- XPATH POPUP SIN FONDOS ----------
XPATH_POPUP_CLOSE = "//button[@data-testid='rk-close-button']"

# ---------- XPATH SESIÓN / LOGIN ----------
XPATH_PORTFOLIO_MENU = "//p[text()='Portfolio']"

# ---------- XPATHS SELL ----------
XPATH_SELL_TAB = "//button[@value='SELL']"
XPATH_SELL_MAX = "//button[normalize-space()='Max']"

XPATH_BUTTON_UP_SELL = "//button[.//span[contains(text(),'Up')]][@data-color='gray' or @data-color='green']"
XPATH_BUTTON_DOWN_SELL = "//button[.//span[contains(text(),'Down')]][@data-color='red']"

# ---------- LEER CASH ----------
XPATH_CASH_BALANCE = "//p[text()='Cash']/ancestor::button//p[contains(text(),'$')]"

# ---------- LOG FECHA Y HORA ----------
XPATH_MARKET_TIME = "//p[@class='text-text-secondary mt-1']"

def lado_contrario(side):
    if side == "UP":
        return "DOWN"
    if side == "DOWN":
        return "UP"
    return None

def lado_que_sube(scream_side, prev, curr):
    if prev is None or curr is None:
        return None
    if curr > prev:
        return scream_side
    elif curr < prev:
        return "DOWN" if scream_side == "UP" else "UP"
    return None


def read_polymarket_day_time(driver):
    try:
        el = WebDriverWait(driver, 2).until(
            EC.presence_of_element_located((By.XPATH, XPATH_MARKET_TIME))
        )
        text = el.text.strip()
        if "," in text:
            day_str, time_str = text.split(",", 1)
            return day_str.strip(), time_str.strip()
        return text, ""
    except Exception as e:
        print(f"⚠️ No se pudo leer el día/hora de Polymarket: {e}")
        return None, None


def forzar_preparacion(driver, side, amount):
    try:
        if side == "UP":
            driver.find_element(By.XPATH, XPATH_BUTTON_UP).click()
        elif side == "DOWN":
            driver.find_element(By.XPATH, XPATH_BUTTON_DOWN).click()
        else:
            return False
        time.sleep(0.05)
        amount_input = driver.find_element(By.XPATH, XPATH_AMOUNT_INPUT)
        amount_input.click()
        amount_input.send_keys("\u0001")
        amount_input.send_keys("\b")
        amount_input.send_keys(str(round(amount, 2)))
        amount_input.send_keys("\t")
        return True
    except Exception as e:
        print(f"⚠️ ERROR forzando preparación {side}: {e}")
        return False

def click_cuidadoso(driver, xpath, timeout=3):
    try:
        btn = WebDriverWait(driver, timeout).until(
            EC.element_to_be_clickable((By.XPATH, xpath))
        )
        driver.execute_script("arguments[0].scrollIntoView({block: 'center'});", btn)
        btn.click()
        return True
    except Exception as e:
        print(f"⚠️ ERROR al clickear {xpath}: {e}")
        return False

def safe_get(driver, url, retries=5, wait_seconds=3):
    for attempt in range(1, retries + 1):
        try:
            driver.get(url)
            return True
        except WebDriverException as e:
            print(f"⚠️ Error de red al cargar {url} (intento {attempt}/{retries})")
            print(f"   → {e}")
            time.sleep(wait_seconds)
    return False

def construir_url_evento(slug: str, event_ts: int):
    return f"https://polymarket.com/event/{slug}-15m-{event_ts}"

def obtener_timestamp_evento_actual():
    now = datetime.now()
    floored_minute = (now.minute // 15) * 15
    interval_start = now.replace(minute=floored_minute, second=0, microsecond=0)
    return int(interval_start.timestamp())

def inicio_intervalo_actual():
    now = datetime.now()
    return now.replace(
        minute=(now.minute // 15) * 15,
        second=0,
        microsecond=0
    )



def banner_goldsky_presente(driver, timeout=0.1):
    try:
        iframe = WebDriverWait(driver, timeout).until(
            EC.presence_of_element_located(
                (By.CSS_SELECTOR, 'iframe[name="intercom-banner-frame"]')
            )
        )
        driver.switch_to.frame(iframe)
        WebDriverWait(driver, timeout).until(
            EC.presence_of_element_located(
                (By.XPATH, "//*[contains(text(),'issue')]")
            )
        )
        return True
    except TimeoutException:
        return False
    finally:
        driver.switch_to.default_content()


def asegurar_sesion_activa(driver, timeout=2):
    try:
        WebDriverWait(driver, timeout).until(
            EC.presence_of_element_located((By.XPATH, XPATH_PORTFOLIO_MENU))
        )
        return True
    except TimeoutException:
        print("🔄 Sesión no visible (Portfolio/Cash). Refrescando página...")
        driver.refresh()
        time.sleep(7)
        return False

def preparar_compra(driver, side: str, amount: float):
    global retry_after_fail
    try:
        if side == "UP":
            driver.find_element(By.XPATH, XPATH_BUTTON_UP).click()
        elif side == "DOWN":
            driver.find_element(By.XPATH, XPATH_BUTTON_DOWN).click()
        else:
            return False
        amount_input = driver.find_element(By.XPATH, XPATH_AMOUNT_INPUT)
        amount_input.click()
        amount_input.clear()
        amount_input.send_keys(str(round(amount, 2)))
        amount_input.send_keys("\t")
        if retry_after_fail:
            time.sleep(0.5)
        time.sleep(0.1)
        WebDriverWait(driver, 2).until(
            lambda d: d.find_element(By.XPATH, XPATH_TRADE_BUTTON)
        )
        return True
    except Exception as e:
        print(f"⚠️ ERROR preparando compra {side}: {e}")
        return False

def verificar_compra(driver, timeout=2):
    try:
        popup = WebDriverWait(driver, timeout).until(
            EC.presence_of_element_located(
                (
                    By.XPATH,
                    "//div[@data-status and (contains(translate(.,'FAILED','failed'),'failed') or @data-status='success')]"
                )
            )
        )
        text = popup.text.lower()
        try:
            popup.find_element(By.XPATH, ".//button[@aria-label='Close']").click()
        except:
            pass
        if "failed" in text:
            print("⚠️ Compra fallida (failed)")
            return False
        print("✅ Compra confirmada (success)")
        return True
    except TimeoutException:
        print("⚠️ Compra sin popup (timeout)")
        return False


def cerrar_popup_si_existe(driver, timeout=2):
    if USE_REAL_FUNDS:
        return
    try:
        btn = WebDriverWait(driver, timeout).until(
            EC.element_to_be_clickable((By.XPATH, XPATH_POPUP_CLOSE))
        )
        btn.click()
        print("ℹ️ Popup sin fondos cerrado")
        time.sleep(0.3)
    except:
        pass


def ejecutar_compra_real(driver):
            try:
                trade_btn = WebDriverWait(driver, 2).until(
                    lambda d: d.find_element(By.XPATH, XPATH_TRADE_BUTTON)
                )
                WebDriverWait(driver, 2).until(lambda d: trade_btn.is_enabled())
                driver.execute_script(
                    "arguments[0].scrollIntoView({block:'center'});", trade_btn
                )
                time.sleep(0.03)
                trade_btn.click()
                return verificar_compra(driver)
            except Exception as e:
                print(f"❌ ERROR ejecutando compra preparada: {e}")
                return False



def ejecutar_venta_total(driver, side):
    try:
        if not click_cuidadoso(driver, XPATH_SELL_TAB):
            return False
        time.sleep(0.05)
        if side == "UP":
            if not click_cuidadoso(driver, XPATH_BUTTON_UP_SELL):
                return False
        elif side == "DOWN":
            if not click_cuidadoso(driver, XPATH_BUTTON_DOWN_SELL):
                return False
        time.sleep(0.05)
        if not click_cuidadoso(driver, XPATH_SELL_MAX):
            return False
        time.sleep(0.1)
        if not click_cuidadoso(driver, XPATH_SELL_MAX):
            return False
        time.sleep(0.1)
        if not click_cuidadoso(driver, XPATH_TRADE_BUTTON):
            return False
        time.sleep(0.05)
        exito = verificar_compra(driver)
        if exito:
            print("🛑 STOP LOSS EJECUTADO → VENTA TOTAL")
        else:
            print("⚠️ STOP LOSS: la venta no se confirmó")
        return exito
    except Exception as e:
        print(f"❌ ERROR EN STOP LOSS: {e}")
        return False

# ---------- PARSE DE PRECIOS ----------
def parse_price_text_to_float(s: str):
    if not s:
        return None
    s = s.strip()
    if "¢" in s:
        try:
            return float(s.replace("¢", "").strip()) / 100
        except:
            return None
    cleaned = s.replace("$", "").replace(",", ".")
    try:
        return float(cleaned)
    except:
        return None

def format_price_usd(value):
    if value is None:
        return "—"
    return f"{value:.2f}"

# ---------- LECTURA DE PRECIOS ----------
def read_price(driver, xpath_button):
    try:
        btn = driver.find_element(By.XPATH, xpath_button)
        price_span = btn.find_element(By.XPATH, XPATH_PRICE_INSIDE_BUTTON)
        raw = price_span.text
        val = parse_price_text_to_float(raw)
        if val is not None:
            return val
    except:
        pass
    try:
        script = """
        const btns = [...document.querySelectorAll("button")];
        for (const b of btns) {
            if (arguments[0] === "UP" && b.innerText.includes("Up")) {
                const m = b.innerText.match(/(\\d+¢|\\d+\\.\\d+)/);
                return m ? m[0] : null;
            }
            if (arguments[0] === "DOWN" && b.innerText.includes("Down")) {
                const m = b.innerText.match(/(\\d+¢|\\d+\\.\\d+)/);
                return m ? m[0] : null;
            }
        }
        return null;
        """
        raw = driver.execute_script(script, "UP" if "Up" in xpath_button else "DOWN")
        return parse_price_text_to_float(raw)
    except:
        return None


def read_cash_balance(driver):
    try:
        el = WebDriverWait(driver, 2).until(
            EC.presence_of_element_located((By.XPATH, XPATH_CASH_BALANCE))
        )
        text = el.text.strip().replace("$", "")
        return float(text)
    except Exception as e:
        print(f"⚠️ No se pudo leer el cash: {e}")
        return None

# ---------- INTERVALOS DE 15 MIN ----------
def tiempo_restante_intervalo():
    now = datetime.now()
    interval_start = now.replace(
        minute=(now.minute // 15) * 15,
        second=0,
        microsecond=0
    )
    next_time = interval_start + timedelta(minutes=15)
    delta = next_time - now
    mins, secs = divmod(int(delta.total_seconds()), 60)
    if mins < 0:
        mins, secs = 0, 0
    return mins, secs

def segundos_restantes_intervalo():
    now = datetime.now()
    interval_start = now.replace(
        minute=(now.minute // 15) * 15,
        second=0,
        microsecond=0
    )
    interval_end = interval_start + timedelta(minutes=15)
    return (interval_end - now).total_seconds()

# ---------- COBERTURA ----------
def calcular_cobertura_estimada(entry_price, entry_amount, opposite_price, target_profit):
    if entry_price is None or opposite_price is None or entry_amount <= 0:
        return None, None, None
    try:
        p1 = float(entry_price)
        p2 = float(opposite_price)
        I1 = float(entry_amount)
        desired_profit = I1 * float(target_profit)
        shares_entry = I1 / p1
        upper_y = shares_entry - I1 - desired_profit
        if p2 <= 0 or p2 >= 1:
            return None, None, None
        denom = (1.0 / p2) - 1.0
        if denom <= 0:
            return None, None, None
        lower_y = (I1 + desired_profit) / denom
        if lower_y <= upper_y and upper_y > 0:
            y = round(lower_y, 2)
            return y, round(lower_y, 2), round(upper_y, 2)
        return None, round(lower_y, 2), round(upper_y, 2)
    except:
        return None, None, None

# ---------- LOG ----------
def iniciar_logger():
    log_filename = f"polymarket_log_{datetime.now():%Y-%m-%d_%H-%M-%S}.txt"
    log_file = open(log_filename, "a", buffering=1, encoding="utf-8")
    class Tee:
        def __init__(self, *files):
            self.files = files
        def write(self, obj):
            for f in self.files:
                f.write(obj)
                f.flush()
        def flush(self):
            for f in self.files:
                f.flush()
    sys.stdout = Tee(sys.__stdout__, log_file)
    sys.stderr = Tee(sys.__stderr__, log_file)
    print(f"📜 Log activo: {log_filename}\n")


def calcular_parametros_adaptativos(
    scream_count,
    max_score,
    total_trades,
    base_min_score=0.1,
    base_max_price=0.60,
    base_score_diff=0.15
):
    scream_factor = min(scream_count / 30.0 * 30, 30)
    score_per_minute = max_score / 15.0
    score_factor = min(score_per_minute / 0.10 * 30, 30)
    trades_factor = min(total_trades / 8.0 * 40, 40)
    volatility_index = scream_factor + score_factor + trades_factor
    
    if volatility_index < 20:
        new_min_score = base_min_score * 0.5
        new_max_price = base_max_price + 0.15
        new_score_diff = base_score_diff * 0.6
        nivel = "MUY_TRANQUILA"
    elif volatility_index < 40:
        new_min_score = base_min_score * 0.75
        new_max_price = base_max_price + 0.10
        new_score_diff = base_score_diff * 0.8
        nivel = "TRANQUILA"
    elif volatility_index < 60:
        new_min_score = base_min_score
        new_max_price = base_max_price
        new_score_diff = base_score_diff
        nivel = "NORMAL"
    elif volatility_index < 80:
        new_min_score = base_min_score * 1.3
        new_max_price = max(base_max_price - 0.05, 0.50)
        new_score_diff = base_score_diff * 1.2
        nivel = "MOVIDA"
    else:
        new_min_score = base_min_score * 1.5
        new_max_price = max(base_max_price - 0.10, 0.50)
        new_score_diff = base_score_diff * 1.3
        nivel = "MUY_MOVIDA"
    
    new_min_score = round(new_min_score, 2)
    new_max_price = round(new_max_price, 2)
    new_score_diff = round(new_score_diff, 2)
    
    return new_min_score, new_max_price, new_score_diff, volatility_index, nivel

# ---------- MAIN ----------
def main():
    iniciar_logger()
    results_file = open("results.txt", "a", encoding="utf-8")

    session_scream_count = 0
    session_max_score = 0.0

    adaptive_min_score = MIN_SCORE_TO_BUY
    adaptive_max_price = MAX_BUY_PRICE
    adaptive_score_diff = SCREAM_SCORE_DIFF_THRESHOLD

    scream_trades_count = {
        "UP": 0,
        "DOWN": 0
    }

    scream_scores = {
        "UP": 0,
        "DOWN": 0
    }

    score_buy_executed = False

    def lado_con_mayor_score():
        if scream_scores["UP"] > scream_scores["DOWN"]:
            return "UP"
        elif scream_scores["DOWN"] > scream_scores["UP"]:
            return "DOWN"
        else:
            return None

    SCREAM_THRESHOLD = 0.03
    prev_up_val = None
    prev_down_val = None
    last_scream_time = None
    resync_prices_after_scream = False
    resync_reads_remaining = 0

    # 🆕 DETECCIÓN DE CONGELAMIENTO
    freeze_counter = 0
    last_up_reading = None
    last_down_reading = None
    page_frozen = False
    skip_next_scream = False

    options = Options()
    options.add_argument("--start-maximized")
    options.add_experimental_option("excludeSwitches", ["enable-automation"])
    options.add_experimental_option("useAutomationExtension", False)
    driver = webdriver.Chrome(service=Service(ChromeDriverManager().install()), options=options)
    driver.get("https://polymarket.com")

    print("Chrome abierto en polymarket.com")
    input("Navega al mercado 15m y pulsa ENTER...")

    current_url = driver.current_url
    m = re.search(r"/event/([^/?]+)-15m-(\d+)", current_url)
    if not m:
        print("❌ No se pudo extraer slug inicial")
        return

    event_slug = m.group(1)
    current_event_ts = int(m.group(2))


    start_time = datetime.now()
    current_event_ts = obtener_timestamp_evento_actual()
    main_side = None
    main_price = None
    main_amount = 0
    main_time = None
    hedge_time = None
    hedge_side = None
    hedge_price = None
    hedge_amount = 0
    profit_secured = 0
    hedge_recorded = False
    late_entry_done = False
    late_entry_side = None
    late_entry_price = None
    late_entry_time = None
    stop_loss_triggered = False
    late_entry_closed = False
    prepared_side = None
    prepared_amount = None
    skip_late_entry_round = False
    retry_after_fail = False
    round_lost_logged = False
    reversal_side = None
    reversal_logged = False
    min_price_up = 0.6
    min_price_down = 0.6
    min_price_up_time = None
    min_price_down_time = None
    market_decided = False
    current_winner = None
    retry_after_fail = False

    max_price_up = 0.0
    max_price_down = 0.0
    max_price_up_time = None
    max_price_down_time = None

    locked_scream_side = None

    scream_ready = False

    screams = []

    # ---------- CONFIRMACIÓN ENTRE TRADES ----------
    first_trade_price = {"UP": None, "DOWN": None}
    max_price_since_first = {"UP": 0.0, "DOWN": 0.0}

    print("\nComenzando monitoreo...\n")

    goldsky_flag = False

    try:
        while True:

            sesion_ok = asegurar_sesion_activa(driver)
            if not sesion_ok:
                prepared_side = None
                prepared_amount = None
                print("🟠 Preparación invalidada por refresh")

            mins, secs = tiempo_restante_intervalo()
            seconds_left = segundos_restantes_intervalo()
            up_val = read_price(driver, XPATH_BUTTON_UP)
            down_val = read_price(driver, XPATH_BUTTON_DOWN)

            # 🆕 DETECCIÓN DE CONGELAMIENTO
            if FREEZE_DETECTION_ENABLED:
                if up_val == last_up_reading and down_val == last_down_reading:
                    freeze_counter += 1
                    
                    if freeze_counter >= FREEZE_THRESHOLD_READS and not page_frozen:
                        page_frozen = True
                        print(f"🧊 PÁGINA CONGELADA detectada (UP={up_val:.2f}, DOWN={down_val:.2f}) durante {freeze_counter} lecturas")
                        results_file.write(
                            f"FREEZE_DETECTED | TIME: {datetime.now():%H:%M:%S} | "
                            f"UP: {up_val:.2f} | DOWN: {down_val:.2f} | "
                            f"READS: {freeze_counter}\n"
                        )
                        results_file.flush()
                    
                    # 🔄 REFRESCAR PÁGINA SI CONGELAMIENTO PROLONGADO
                    if freeze_counter >= FREEZE_REFRESH_THRESHOLD:
                        print(f"🔄 REFRESCANDO PÁGINA (congelada {freeze_counter} lecturas)")
                        driver.refresh()
                        time.sleep(7)
                        freeze_counter = 0
                        page_frozen = False
                        skip_next_scream = True  # Ignorar el próximo SCREAM después del refresh
                        prepared_side = None
                        prepared_amount = None
                        prev_up_val = None
                        prev_down_val = None
                        continue
                        
                else:
                    if page_frozen:
                        print(f"✅ PÁGINA DESCONGELADA (UP={up_val:.2f}, DOWN={down_val:.2f})")
                        results_file.write(
                            f"FREEZE_RECOVERED | TIME: {datetime.now():%H:%M:%S} | "
                            f"UP: {up_val:.2f} | DOWN: {down_val:.2f}\n"
                        )
                        results_file.flush()
                        page_frozen = False
                        skip_next_scream = FREEZE_AFTER_SCREAM_SKIP  # Ignorar el siguiente SCREAM
                    
                    freeze_counter = 0
                
                last_up_reading = up_val
                last_down_reading = down_val

            for s in screams:
                if s["side"] == "UP" and up_val is not None:
                    if up_val > s["max_price"]:
                        s["max_price"] = up_val
                elif s["side"] == "DOWN" and down_val is not None:
                    if down_val > s["max_price"]:
                        s["max_price"] = down_val

            if resync_prices_after_scream:
                prev_up_val = up_val
                prev_down_val = down_val
                resync_reads_remaining -= 1
                if resync_reads_remaining <= 0:
                    resync_prices_after_scream = False
                    last_scream_time = datetime.now()
                time.sleep(POLL_INTERVAL)
                continue

            if up_val is not None and MIN_REAL_PRICE <= up_val <= MAX_REAL_PRICE:
                if min_price_up is None or up_val < min_price_up:
                    min_price_up = up_val
                    mins_left, secs_left = tiempo_restante_intervalo()
                    min_price_up_time = f"{mins_left}:{secs_left:02d}"

            if down_val is not None and MIN_REAL_PRICE <= down_val <= MAX_REAL_PRICE:
                if min_price_down is None or down_val < min_price_down:
                    min_price_down = down_val
                    mins_left, secs_left = tiempo_restante_intervalo()
                    min_price_down_time = f"{mins_left}:{secs_left:02d}"

            if up_val is not None and MIN_REAL_PRICE <= up_val <= MAX_REAL_PRICE:
                if up_val > max_price_up:
                    max_price_up = up_val
                    mins_left, secs_left = tiempo_restante_intervalo()
                    max_price_up_time = f"{mins_left}:{secs_left:02d}"

            if down_val is not None and MIN_REAL_PRICE <= down_val <= MAX_REAL_PRICE:
                if down_val > max_price_down:
                    max_price_down = down_val
                    mins_left, secs_left = tiempo_restante_intervalo()
                    max_price_down_time = f"{mins_left}:{secs_left:02d}"

            # ---------- ACTUALIZAR MAX DESDE PRIMER TRADE (confirmación) ----------
            if up_val is not None and first_trade_price["UP"] is not None:
                if up_val > max_price_since_first["UP"]:
                    max_price_since_first["UP"] = up_val
            if down_val is not None and first_trade_price["DOWN"] is not None:
                if down_val > max_price_since_first["DOWN"]:
                    max_price_since_first["DOWN"] = down_val
                if 0.0 < up_val < 1.0 and MIN_REAL_PRICE <= down_val <= MAX_REAL_PRICE:
                    if up_val > down_val:
                        current_winner = "UP"
                    elif down_val > up_val:
                        current_winner = "DOWN"
                    else:
                        current_winner = "TIE"
            elif up_val is not None and 0.0 < up_val < 1.0:
                current_winner = "UP"
            elif down_val is not None and MIN_REAL_PRICE <= down_val <= MAX_REAL_PRICE:
                current_winner = "DOWN"


            event_elapsed_seconds = (datetime.now() - start_time).total_seconds()
            def is_real_scream(prev, curr, threshold=SCREAM_THRESHOLD):
                nonlocal last_scream_time
                now = datetime.now()
                if last_scream_time and (now - last_scream_time).total_seconds() < SCREAM_COOLDOWN_SECONDS:
                    return False
                if prev is None or curr is None:
                    return False
                if prev <= 0.01 or curr <= 0.01:
                    return False
                if prev >= 0.99 or curr >= 0.99:
                    return False
                if abs(curr - prev) >= threshold:
                    last_scream_time = now
                    return True
                return False

            # 🆕 SKIP SCREAM SI ACABAMOS DE DESCONGELAR
            if skip_next_scream and not resync_prices_after_scream:
                if is_real_scream(prev_up_val, up_val) or is_real_scream(prev_down_val, down_val):
                    print("🚫 SCREAM ignorado (post-descongelamiento)")
                    results_file.write(
                        f"SCREAM_SKIP | REASON: POST_FREEZE | "
                        f"TIME: {datetime.now():%H:%M:%S}\n"
                    )
                    results_file.flush()
                    skip_next_scream = False
                    prev_up_val = up_val
                    prev_down_val = down_val
                    resync_prices_after_scream = True
                    resync_reads_remaining = 2
                    continue


            if not resync_prices_after_scream and is_real_scream(prev_up_val, up_val):
                mins_left, secs_left = tiempo_restante_intervalo()
                seconds_left = segundos_restantes_intervalo()
                mins_passed = (datetime.now() - inicio_intervalo_actual()).total_seconds() / 60

                lado_detectado = lado_que_sube("UP", prev_up_val, up_val)

                if scream_scores["UP"] > scream_scores["DOWN"]:
                    lado_compra = "UP"
                elif scream_scores["DOWN"] > scream_scores["UP"]:
                    lado_compra = "DOWN"
                else:
                    lado_compra = None

                delta_up = up_val - prev_up_val

                session_scream_count += 1

                current_max_score = max(scream_scores["UP"], scream_scores["DOWN"])
                if current_max_score > session_max_score:
                    session_max_score = current_max_score

                if delta_up > 0:
                    scream_scores["UP"] = round(scream_scores["UP"] + delta_up, 2)
                elif delta_up < 0:
                    scream_scores["DOWN"] = round(scream_scores["DOWN"] + abs(delta_up), 2)

                mins_left, secs_left = tiempo_restante_intervalo()
                results_file.write(
                    f"SCREAM | TIME_LEFT {mins_left}:{secs_left:02d} | SIDE: UP | "
                    f"PREV: {prev_up_val:.2f} | NOW: {up_val:.2f} | "
                    f"SCORE_UP: {scream_scores['UP']:.2f} | SCORE_DOWN: {scream_scores['DOWN']:.2f}\n"
                )
                results_file.flush()
                print(f"⚡ SCREAM UP {prev_up_val:.2f} → {up_val:.2f} | SCORE UP: {scream_scores['UP']} | SCORE DOWN: {scream_scores['DOWN']}")


                score_diff = abs(scream_scores["UP"] - scream_scores["DOWN"])
                max_score = max(scream_scores["UP"], scream_scores["DOWN"])

                if (mins_passed >= LATE_ENTRY_START_MINUTE and 
                    seconds_left > NO_BUY_LAST_SECONDS and 
                    score_diff >= adaptive_score_diff and 
                    max_score >= adaptive_min_score):
                    if lado_compra:

                        if scream_trades_count[lado_compra] >= MAX_SCREAM_TRADES_PER_SIDE:
                            skip_msg = (
                                f"SCREAM_SKIP | REASON: MAX_TRADES | SIDE: {lado_compra} | "
                                f"MAX: {MAX_SCREAM_TRADES_PER_SIDE} | "
                                f"TIME_LEFT: {mins_left}:{secs_left:02d}\n"
                            )
                            results_file.write(skip_msg)
                            results_file.flush()
                            print(f"🚫 SCREAM BUY ignorada: máximo de trades alcanzado para {lado_compra}")

                        elif (up_val if lado_compra == "UP" else down_val) > adaptive_max_price:
                            price_to_check = up_val if lado_compra == "UP" else down_val
                            skip_msg = (
                                f"SCREAM_SKIP | REASON: PRICE | SIDE: {lado_compra} | "
                                f"PRICE: {price_to_check:.2f} | MAX: {adaptive_max_price:.2f} | "
                                f"TIME_LEFT: {mins_left}:{secs_left:02d}\n"
                            )
                            results_file.write(skip_msg)
                            results_file.flush()
                            print(f"🚫 SCREAM BUY ignorada: precio {price_to_check:.2f} > MAX_BUY_PRICE")
                        else:
                            
                            # 🔧 FIX 1: VERIFICAR BLOQUEO ANTES DE COMPRAR
                            if locked_scream_side is not None and lado_compra != locked_scream_side:
                                results_file.write(
                                    f"SCREAM_SKIP | REASON: SIDE_LOCKED | "
                                    f"LOCKED: {locked_scream_side} | ATTEMPTED: {lado_compra} | "
                                    f"TIME_LEFT: {mins_left}:{secs_left:02d}\n"
                                )
                                results_file.flush()
                                print(f"🔒 SCREAM ignorado: lado bloqueado en {locked_scream_side}, intentó comprar {lado_compra}")
                                prev_up_val = up_val
                                prev_down_val = down_val
                                time.sleep(POLL_INTERVAL)
                                continue


                            # 🔍 CHECK DE CONFIRMACIÓN: trades 2+ requieren subida suficiente
                            if scream_trades_count[lado_compra] >= 1 and first_trade_price[lado_compra] is not None:
                                subida_actual = max_price_since_first[lado_compra] - first_trade_price[lado_compra]
                                if subida_actual < CONFIRMATION_THRESHOLD:
                                    skip_msg = (
                                        f"SCREAM_SKIP | REASON: CONFIRMATION | SIDE: {lado_compra} | "
                                        f"FIRST_PRICE: {first_trade_price[lado_compra]:.2f} | "
                                        f"MAX_SINCE: {max_price_since_first[lado_compra]:.2f} | "
                                        f"SUBIDA: {subida_actual:+.2f} | NEED: +{CONFIRMATION_THRESHOLD:.2f} | "
                                        f"TIME_LEFT: {mins_left}:{secs_left:02d}\n"
                                    )
                                    results_file.write(skip_msg)
                                    results_file.flush()
                                    print(f"🔍 CONFIRM BLOQUEADO: subida {subida_actual:+.2f} < +{CONFIRMATION_THRESHOLD:.2f}")
                                    prev_up_val = up_val
                                    prev_down_val = down_val
                                    time.sleep(POLL_INTERVAL)
                                    continue


                            for attempt in range(1, SCREAM_MAX_RETRIES + 1):
                                print(f"🔁 SCREAM BUY intento {attempt}/{SCREAM_MAX_RETRIES}")

                                preparar_compra(driver, lado_compra, LATE_ENTRY_AMOUNT)
                                success = ejecutar_compra_real(driver)

                                if success:
                                    print("✅ SCREAM BUY confirmada")
                                    break
                                else:
                                    print("❌ SCREAM BUY falló")
                                    time.sleep(SCREAM_RETRY_DELAY)

                            if success:

                                buy_price = up_val if lado_compra == "UP" else down_val

                                results_file.write(
                                    f"SCREAM_BUY | TIME: {datetime.now():%H:%M:%S} | "
                                    f"SIDE: {lado_compra} | "
                                    f"PRICE: {up_val if lado_compra=='UP' else down_val:.2f} | "
                                    f"TIME_LEFT: {mins_left}:{secs_left:02d}\n"
                                )
                                results_file.flush()


                                scream_trades_count[lado_compra] += 1

                                # 🔍 GUARDAR precio del primer trade (confirmación)
                                if first_trade_price[lado_compra] is None:
                                    first_trade_price[lado_compra] = buy_price
                                    max_price_since_first[lado_compra] = buy_price
                                    print(f"🔍 PRIMER TRADE {lado_compra} guardado @ {buy_price:.2f}")


                                # 🔧 FIX 2: BLOQUEAR INMEDIATAMENTE DESPUÉS DEL PRIMER TRADE
                                if locked_scream_side is None:
                                    locked_scream_side = lado_compra  # ✅ BLOQUEA EN EL 1ER TRADE

                                    msg = (
                                        f"SCREAM_LOCK | TIME: {datetime.now():%H:%M:%S} | "
                                        f"SIDE: {locked_scream_side} | "
                                        f"TRADES_UP: {scream_trades_count['UP']} | "
                                        f"TRADES_DOWN: {scream_trades_count['DOWN']} | "
                                        f"TIME_LEFT: {mins_left}:{secs_left:02d}\n"
                                    )

                                    print(f"🔐 SCREAM SIDE LOCKED → {locked_scream_side}")
                                    results_file.write(msg)
                                    results_file.flush()

                                screams.append({
                                    "side": lado_compra,
                                    "buy_price": buy_price,
                                    "max_price": buy_price,
                                    "time": datetime.now().strftime("%H:%M:%S")
                                })
                                
                                # ✅ RESETEAR PREPARACIÓN DESPUÉS DE COMPRAR
                                prepared_side = None
                                prepared_amount = None

                            else:
                                print("🚫 SCREAM BUY abortada tras reintentos")
                resync_prices_after_scream = True
                resync_reads_remaining = 2


            if not resync_prices_after_scream and is_real_scream(prev_down_val, down_val):
                mins_left, secs_left = tiempo_restante_intervalo()
                seconds_left = segundos_restantes_intervalo()
                mins_passed = (datetime.now() - inicio_intervalo_actual()).total_seconds() / 60

                lado_detectado = lado_que_sube("DOWN", prev_down_val, down_val)

                if scream_scores["UP"] > scream_scores["DOWN"]:
                    lado_compra = "UP"
                elif scream_scores["DOWN"] > scream_scores["UP"]:
                    lado_compra = "DOWN"
                else:
                    lado_compra = None

                delta_down = down_val - prev_down_val

                session_scream_count += 1

                current_max_score = max(scream_scores["UP"], scream_scores["DOWN"])
                if current_max_score > session_max_score:
                    session_max_score = current_max_score

                if delta_down > 0:
                    scream_scores["DOWN"] = round(scream_scores["DOWN"] + delta_down, 2)
                elif delta_down < 0:
                    scream_scores["UP"] = round(scream_scores["UP"] + abs(delta_down), 2)

                mins_left, secs_left = tiempo_restante_intervalo()
                results_file.write(
                    f"SCREAM | TIME_LEFT {mins_left}:{secs_left:02d} | SIDE: DOWN | "
                    f"PREV: {prev_down_val:.2f} | NOW: {down_val:.2f} | "
                    f"SCORE_UP: {scream_scores['UP']:.2f} | SCORE_DOWN: {scream_scores['DOWN']:.2f}\n"
                )
                results_file.flush()
                print(f"⚡ SCREAM DOWN {prev_down_val:.2f} → {down_val:.2f} | SCORE UP: {scream_scores['UP']} | SCORE DOWN: {scream_scores['DOWN']}")


                score_diff = abs(scream_scores["UP"] - scream_scores["DOWN"])
                max_score = max(scream_scores["UP"], scream_scores["DOWN"])

                if (mins_passed >= LATE_ENTRY_START_MINUTE and 
                    seconds_left > NO_BUY_LAST_SECONDS and 
                    score_diff >= adaptive_score_diff and 
                    max_score >= adaptive_min_score):
                    if lado_compra:

                        if scream_trades_count[lado_compra] >= MAX_SCREAM_TRADES_PER_SIDE:
                            skip_msg = (
                                f"SCREAM_SKIP | REASON: MAX_TRADES | SIDE: {lado_compra} | "
                                f"MAX: {MAX_SCREAM_TRADES_PER_SIDE} | "
                                f"TIME_LEFT: {mins_left}:{secs_left:02d}\n"
                            )
                            results_file.write(skip_msg)
                            results_file.flush()
                            print(f"🚫 SCREAM BUY ignorada: máximo de trades alcanzado para {lado_compra}")

                        elif (up_val if lado_compra == "UP" else down_val) > adaptive_max_price:
                            price_to_check = up_val if lado_compra == "UP" else down_val
                            skip_msg = (
                                f"SCREAM_SKIP | REASON: PRICE | SIDE: {lado_compra} | "
                                f"PRICE: {price_to_check:.2f} | MAX: {adaptive_max_price:.2f} | "
                                f"TIME_LEFT: {mins_left}:{secs_left:02d}\n"
                            )
                            results_file.write(skip_msg)
                            results_file.flush()
                            print(f"🚫 SCREAM BUY ignorada: precio {price_to_check:.2f} > MAX_BUY_PRICE")
                        else:
                            
                            # 🔧 FIX 1: VERIFICAR BLOQUEO ANTES DE COMPRAR
                            if locked_scream_side is not None and lado_compra != locked_scream_side:
                                results_file.write(
                                    f"SCREAM_SKIP | REASON: SIDE_LOCKED | "
                                    f"LOCKED: {locked_scream_side} | ATTEMPTED: {lado_compra} | "
                                    f"TIME_LEFT: {mins_left}:{secs_left:02d}\n"
                                )
                                results_file.flush()
                                print(f"🔒 SCREAM ignorado: lado bloqueado en {locked_scream_side}, intentó comprar {lado_compra}")
                                prev_up_val = up_val
                                prev_down_val = down_val
                                time.sleep(POLL_INTERVAL)
                                continue


                            # 🔍 CHECK DE CONFIRMACIÓN: trades 2+ requieren subida suficiente
                            if scream_trades_count[lado_compra] >= 1 and first_trade_price[lado_compra] is not None:
                                subida_actual = max_price_since_first[lado_compra] - first_trade_price[lado_compra]
                                if subida_actual < CONFIRMATION_THRESHOLD:
                                    skip_msg = (
                                        f"SCREAM_SKIP | REASON: CONFIRMATION | SIDE: {lado_compra} | "
                                        f"FIRST_PRICE: {first_trade_price[lado_compra]:.2f} | "
                                        f"MAX_SINCE: {max_price_since_first[lado_compra]:.2f} | "
                                        f"SUBIDA: {subida_actual:+.2f} | NEED: +{CONFIRMATION_THRESHOLD:.2f} | "
                                        f"TIME_LEFT: {mins_left}:{secs_left:02d}\n"
                                    )
                                    results_file.write(skip_msg)
                                    results_file.flush()
                                    print(f"🔍 CONFIRM BLOQUEADO: subida {subida_actual:+.2f} < +{CONFIRMATION_THRESHOLD:.2f}")
                                    prev_up_val = up_val
                                    prev_down_val = down_val
                                    time.sleep(POLL_INTERVAL)
                                    continue


                            for attempt in range(1, SCREAM_MAX_RETRIES + 1):
                                print(f"🔁 SCREAM BUY intento {attempt}/{SCREAM_MAX_RETRIES}")

                                preparar_compra(driver, lado_compra, LATE_ENTRY_AMOUNT)
                                success = ejecutar_compra_real(driver)

                                if success:
                                    print("✅ SCREAM BUY confirmada")
                                    break
                                else:
                                    print("❌ SCREAM BUY falló")
                                    time.sleep(SCREAM_RETRY_DELAY)

                            if success:

                                buy_price = up_val if lado_compra == "UP" else down_val

                                results_file.write(
                                    f"SCREAM_BUY | TIME: {datetime.now():%H:%M:%S} | "
                                    f"SIDE: {lado_compra} | "
                                    f"PRICE: {up_val if lado_compra=='UP' else down_val:.2f} | "
                                    f"TIME_LEFT: {mins_left}:{secs_left:02d}\n"
                                )

                                results_file.flush()

                                scream_trades_count[lado_compra] += 1

                                # 🔍 GUARDAR precio del primer trade (confirmación)
                                if first_trade_price[lado_compra] is None:
                                    first_trade_price[lado_compra] = buy_price
                                    max_price_since_first[lado_compra] = buy_price
                                    print(f"🔍 PRIMER TRADE {lado_compra} guardado @ {buy_price:.2f}")


                                # 🔧 FIX 2: BLOQUEAR INMEDIATAMENTE DESPUÉS DEL PRIMER TRADE
                                if locked_scream_side is None:
                                    locked_scream_side = lado_compra  # ✅ BLOQUEA EN EL 1ER TRADE

                                    msg = (
                                        f"SCREAM_LOCK | TIME: {datetime.now():%H:%M:%S} | "
                                        f"SIDE: {locked_scream_side} | "
                                        f"TRADES_UP: {scream_trades_count['UP']} | "
                                        f"TRADES_DOWN: {scream_trades_count['DOWN']} | "
                                        f"TIME_LEFT: {mins_left}:{secs_left:02d}\n"
                                    )

                                    print(f"🔐 SCREAM SIDE LOCKED → {locked_scream_side}")
                                    results_file.write(msg)
                                    results_file.flush()

                                screams.append({
                                    "side": lado_compra,
                                    "buy_price": buy_price,
                                    "max_price": buy_price,
                                    "time": datetime.now().strftime("%H:%M:%S")
                                })
                                
                                # ✅ RESETEAR PREPARACIÓN DESPUÉS DE COMPRAR
                                prepared_side = None
                                prepared_amount = None

                            else:
                                print("🚫 SCREAM BUY abortada tras reintentos")
                resync_prices_after_scream = True
                resync_reads_remaining = 2



            prev_up_val = up_val
            prev_down_val = down_val

            up_str = format_price_usd(up_val)
            down_str = format_price_usd(down_val)
            
            # 🆕 MOSTRAR STATUS DE CONGELAMIENTO
            freeze_indicator = " 🧊 FROZEN" if page_frozen else ""
            print(f"UP {up_str} | DOWN {down_str} | Time left: {mins}:{secs:02d} | Winner: {current_winner or 'N/A'} | Score UP: {scream_scores['UP']:.2f} | Score DOWN: {scream_scores['DOWN']:.2f}{freeze_indicator}")

            nuevo_event_ts = obtener_timestamp_evento_actual()

            if nuevo_event_ts != current_event_ts:

                final_winner = current_winner
                final_min_up = min_price_up
                final_min_up_time = min_price_up_time
                final_min_down = min_price_down
                final_min_down_time = min_price_down_time

                final_max_up = max_price_up
                final_max_up_time = max_price_up_time
                final_max_down = max_price_down
                final_max_down_time = max_price_down_time

                now = datetime.now()
                session_time = now.replace(
                    minute=(now.minute // 15) * 15,
                    second=0,
                    microsecond=0
                )

                results_file.write(
                    f"STATS | WINNER: {final_winner or 'N/A'} | "
                    f"MIN_UP: {final_min_up:.2f} TIME LEFT {final_min_up_time or '—'} | "
                    f"MAX_UP: {final_max_up:.2f} TIME LEFT {final_max_up_time or '—'} | "
                    f"MIN_DOWN: {final_min_down:.2f} TIME LEFT {final_min_down_time or '—'} | "
                    f"MAX_DOWN: {final_max_down:.2f} TIME LEFT {final_max_down_time or '—'}\n"
                )
                results_file.flush()

                for s in screams:
                    results_file.write(
                        f"SCREAM_RESULT | SIDE: {s['side']} | "
                        f"BUY_PRICE: {s['buy_price']:.2f} | "
                        f"MAX_REACHED: {s['max_price']:.2f} | "
                        f"TIME: {s['time']}\n"
                    )

                total_trades = scream_trades_count["UP"] + scream_trades_count["DOWN"]

                new_min_score, new_max_price, new_score_diff, vol_index, vol_nivel = calcular_parametros_adaptativos(
                    scream_count=session_scream_count,
                    max_score=session_max_score,
                    total_trades=total_trades
                )

                results_file.write(
                    f"ADAPTIVE | VOLATILITY: {vol_index:.1f} ({vol_nivel}) | "
                    f"SCREAMS: {session_scream_count} | MAX_SCORE: {session_max_score:.2f} | "
                    f"TRADES: {total_trades}\n"
                )

                results_file.write(
                    f"ADAPTIVE | PARAMS OLD → NEW | "
                    f"MIN_SCORE: {adaptive_min_score:.2f} → {new_min_score:.2f} | "
                    f"MAX_PRICE: {adaptive_max_price:.2f} → {new_max_price:.2f} | "
                    f"SCORE_DIFF: {adaptive_score_diff:.2f} → {new_score_diff:.2f}\n"
                )
                results_file.flush()

                print(f"\n🔧 AJUSTE ADAPTATIVO | Sesión {vol_nivel} (volatilidad {vol_index:.1f})")
                print(f"   MIN_SCORE: {adaptive_min_score:.2f} → {new_min_score:.2f}")
                print(f"   MAX_PRICE: {adaptive_max_price:.2f} → {new_max_price:.2f}")
                print(f"   SCORE_DIFF: {adaptive_score_diff:.2f} → {new_score_diff:.2f}\n")

                adaptive_min_score = new_min_score
                adaptive_max_price = new_max_price
                adaptive_score_diff = new_score_diff

                results_file.write("\n===== SESSION =====\n")

                day_str, time_str = read_polymarket_day_time(driver)
                if day_str and time_str:
                    results_file.write(f"📅 Polymarket: {day_str} | {time_str} (HORARIO SESION DE ARRIBA) \n")
                else:
                    results_file.write("📅 Polymarket: N/A\n")

                last_hit_99 = None

                main_side = None
                main_price = None
                main_amount = 0
                hedge_side = None
                hedge_price = None
                hedge_amount = 0
                profit_secured = 0
                hedge_recorded = False
                main_time = None
                hedge_time = None
                late_entry_done = False
                late_entry_side = None
                late_entry_price = None
                late_entry_time = None
                stop_loss_triggered = False
                late_entry_closed = False
                prepared_side = None
                prepared_amount = None
                skip_late_entry_round = False
                retry_after_fail = False
                round_lost_logged = False
                reversal_side = None
                reversal_logged = False
                min_price_up = 0.6
                min_price_down = 0.6
                min_price_up_time = None
                min_price_down_time = None
                market_decided = False
                current_winner = None
                prev_up_val = None
                prev_down_val = None
                retry_after_fail = False
                scream_trades_count = {
                    "UP": 0,
                    "DOWN": 0
                }
                screams = []
                max_price_up = 0.0
                max_price_down = 0.0
                max_price_up_time = None
                max_price_down_time = None
                locked_scream_side = None

                scream_scores = {
                    "UP": 0,
                    "DOWN": 0
                }

                # ---------- RESET CONFIRMACIÓN ----------
                first_trade_price = {"UP": None, "DOWN": None}
                max_price_since_first = {"UP": 0.0, "DOWN": 0.0}

                scream_ready = False
                score_buy_executed = False

                session_scream_count = 0
                session_max_score = 0.0

                # 🆕 RESET FREEZE DETECTION
                freeze_counter = 0
                last_up_reading = None
                last_down_reading = None
                page_frozen = False
                skip_next_scream = False


                start_time = datetime.now()

                next_event_ts = current_event_ts + 900
                next_url = construir_url_evento(event_slug, next_event_ts)

                print(f"⏭ Pasando al siguiente evento: {next_url}")

                time.sleep(1.5)

                if not safe_get(driver, next_url):
                    print("❌ No se pudo cargar el siguiente evento tras varios intentos.")
                    print("⏸ Bot detenido por seguridad.")
                    break

                start_time = datetime.now()
                current_event_ts = next_event_ts

                continue

            interval_start = inicio_intervalo_actual()
            mins_passed = (datetime.now() - interval_start).total_seconds() / 60

            if not scream_ready and mins_passed >= LATE_ENTRY_START_MINUTE:
                scream_ready = True
                print(f"🟢 SCREAM READY | Bot listo para operar a partir de {mins_passed:.2f} min")
                results_file.write(f"SCREAM_READY | TIME: {datetime.now():%H:%M:%S} | MIN_PASSED: {mins_passed:.2f}\n")
                results_file.flush()

            # ✅ LÓGICA MEJORADA: PREPARAR SIEMPRE EL LADO CON MÁS SCORE (SIN THRESHOLD)
            side_to_prepare = None

            if scream_scores["UP"] > scream_scores["DOWN"]:
                side_to_prepare = "UP"
            elif scream_scores["DOWN"] > scream_scores["UP"]:
                side_to_prepare = "DOWN"
            else:
                # En caso de empate (ambos 0.00 o iguales), preparar UP
                side_to_prepare = "UP"

            if side_to_prepare:
                price_to_check = up_val if side_to_prepare == "UP" else down_val
                
                # ✅ PREPARAR SIEMPRE si el precio es válido (sin PREPARE_THRESHOLD)
                if price_to_check is not None and MIN_REAL_PRICE <= price_to_check <= MAX_REAL_PRICE:
                    # ✅ PREPARAR SI: (1) lado diferente O (2) cantidad diferente O (3) nada preparado
                    if prepared_side != side_to_prepare or prepared_amount != LATE_ENTRY_AMOUNT:
                        if forzar_preparacion(driver, side_to_prepare, LATE_ENTRY_AMOUNT):
                            prepared_side = side_to_prepare
                            prepared_amount = LATE_ENTRY_AMOUNT
                            print(f"🟡 {side_to_prepare} preparado a {price_to_check:.2f} | Score UP: {scream_scores['UP']:.2f} | Score DOWN: {scream_scores['DOWN']:.2f}")


            if (
                STRATEGY_MODE == "LATE_ENTRY"
                and not late_entry_done
                and not skip_late_entry_round
                and mins_passed >= LATE_ENTRY_START_MINUTE
                and seconds_left > NO_BUY_LAST_SECONDS
            ):
                side_to_buy = None
                if up_val is not None and up_val >= LATE_ENTRY_THRESHOLD:
                    side_to_buy = "UP"
                if down_val is not None and down_val >= LATE_ENTRY_THRESHOLD:
                    side_to_buy = "DOWN"

                if side_to_buy:
                    print(f"🔥 DISPARANDO COMPRA {side_to_buy}")

                    if prepared_side != side_to_buy or prepared_amount != LATE_ENTRY_AMOUNT:
                        preparar_compra(driver, side_to_buy, LATE_ENTRY_AMOUNT)
                        prepared_side = side_to_buy
                        prepared_amount = LATE_ENTRY_AMOUNT
                        print(f"🟡 Preparado {side_to_buy} nuevamente")

                    success = ejecutar_compra_real(driver)
                    if success:
                        late_entry_done = True
                        late_entry_side = side_to_buy
                        late_entry_price = up_val if side_to_buy == "UP" else down_val
                        late_entry_time = datetime.now()
                        print("✅ LATE ENTRY EJECUTADA")
                        results_file.write(
                            f"BUY | TIME: {late_entry_time:%H:%M:%S} | "
                            f"SIDE: {late_entry_side} | "
                            f"PRICE: {late_entry_price:.2f} | "
                            f"TIME_LEFT: {mins}:{secs:02d}\n"
                        )
                        results_file.flush()
                        
                        # ✅ RESETEAR PREPARACIÓN DESPUÉS DE COMPRAR
                        prepared_side = None
                        prepared_amount = None
                    else:
                        print("⚠️ Compra fallida, se reintentará...")
                        prepared_side = None
                        prepared_amount = None
                        retry_after_fail = True   

            if reversal_side and not reversal_logged:
                watched_price = up_val if reversal_side == "UP" else down_val

                if watched_price is not None and 0.01 <= watched_price <= 0.02:
                    print(
                        f"🔄 REVERSAL | SIDE: {reversal_side} | PRICE HIT {watched_price:.2f}"
                    )

                    results_file.write(
                        f"REVERSAL | TIME: {datetime.now():%H:%M:%S} | "
                        f"SIDE: {reversal_side} | PRICE: {watched_price:.2f}\n"
                    )
                    results_file.flush()

                    reversal_logged = True



            if (
                STRATEGY_MODE == "LATE_ENTRY"
                and late_entry_done
                and not round_lost_logged
            ):
                current_price = up_val if late_entry_side == "UP" else down_val

                if current_price is not None and 0.01 <= current_price <= 0.02:
                    cash_left = read_cash_balance(driver)
                    msg = (
                        f"❌ RONDA PERDIDA | SIDE: {late_entry_side} | "
                        f"PRICE HIT {current_price:.2f}"
                    )
                    
                    print(
                        f"{msg} | CASH: ${cash_left:.2f}"
                        if cash_left is not None else msg
                    )

                    results_file.write(
                        f"LOSS | TIME: {datetime.now():%H:%M:%S} | "
                        f"SIDE: {late_entry_side} | PRICE: {current_price:.2f}"
                        + (f" | CASH: ${cash_left:.2f}" if cash_left is not None else "")
                        + "\n"
                    )
                    results_file.flush()

                    round_lost_logged = True


            if (
                STRATEGY_MODE == "LATE_ENTRY"
                and late_entry_done
                and not late_entry_closed
                and not stop_loss_triggered
            ):
                current_price = up_val if late_entry_side == "UP" else down_val

                if current_price is not None and current_price > 0 and current_price <= STOP_LOSS_PRICE:
                        print(f"🛑 STOP LOSS activado a {current_price:.2f}")
                        if ejecutar_venta_total(driver, late_entry_side):
                            stop_loss_triggered = True
                            late_entry_closed = True

                            results_file.write(
                                f"STOP | TIME: {datetime.now():%H:%M:%S} | "
                                f"SIDE: {late_entry_side} | PRICE: {current_price:.2f}\n"
                            )
                            results_file.flush()



            if STRATEGY_MODE == "EARLY_HEDGE":

                if main_side is None and not goldsky_flag:
                    if mins_passed <= INITIAL_TRADE_WINDOW_MINUTES:
                        if up_val is not None and up_val <= BUY_THRESHOLD:
                            if ejecutar_compra_real(driver, "UP", INITIAL_INVESTMENT):
                                main_side = "UP"
                                main_price = up_val
                                main_amount = INITIAL_INVESTMENT
                                main_time = datetime.now()
                                print(f"🟢 Comprado UP a {main_price:.2f}")

                        elif down_val is not None and down_val <= BUY_THRESHOLD:
                            if ejecutar_compra_real(driver, "DOWN", INITIAL_INVESTMENT):
                                main_side = "DOWN"
                                main_price = down_val
                                main_amount = INITIAL_INVESTMENT
                                main_time = datetime.now()
                                print(f"🔴 Comprado DOWN a {main_price:.2f}")
                    else:
                        print("⏱ Ventana de compra inicial cerrada (esperando siguiente evento)")

                if main_side == "UP" and down_val:
                    y, low, high = calcular_cobertura_estimada(main_price, main_amount, down_val, TARGET_PROFIT)
                    if y and not hedge_recorded:
                        if ejecutar_compra_real(driver, "DOWN", y):
                            hedge_side = "DOWN"
                            hedge_time = datetime.now()
                            hedge_price = down_val
                            hedge_amount = y
                            profit_secured = TARGET_PROFIT * main_amount
                            hedge_recorded = True
                            print(f"🔔 ARBITRAJE EJECUTADO: DOWN {hedge_amount} a {hedge_price:.2f}")
                        else:
                            print(f"🕓 Esperando cobertura: DOWN actualmente {down_val:.2f}, rango válido {low}-{high}")

                elif main_side == "DOWN" and up_val:
                    y, low, high = calcular_cobertura_estimada(main_price, main_amount, up_val, TARGET_PROFIT)
                    if y and not hedge_recorded:
                        if ejecutar_compra_real(driver, "UP", y):
                            hedge_side = "UP"
                            hedge_time = datetime.now()
                            hedge_price = up_val
                            hedge_amount = y
                            profit_secured = TARGET_PROFIT * main_amount
                            hedge_recorded = True
                            print(f"🔔 ARBITRAJE EJECUTADO: UP {hedge_amount} a {hedge_price:.2f}")
                        else:
                            print(f"🕓 Esperando cobertura: UP actualmente {up_val:.2f}, rango válido {low}-{high}")

            time.sleep(POLL_INTERVAL)

    except KeyboardInterrupt:
        print("Saliendo...")
        results_file.close()
        driver.quit()

if __name__ == "__main__":
    main()