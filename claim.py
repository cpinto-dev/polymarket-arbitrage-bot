import time
from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.chrome.service import Service
from selenium.webdriver.chrome.options import Options
from webdriver_manager.chrome import ChromeDriverManager
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from selenium.common.exceptions import TimeoutException

# ---------- CONFIG ----------
CHECK_INTERVAL = 10  # segundos

XPATH_CLAIM_BUTTON = "//button[.//text()[contains(.,'Claim')]]"
XPATH_CLAIM_PROCEEDS = "//button[.//text()[contains(.,'Claim proceeds')]]"

# ---------- AUTO SELL FAILSAFE ----------
SELL_WAIT_SECONDS = 60 * 60  # 60 minutos

# ---------- XPATH BOTÓN SELL SIMPLE ----------
XPATH_SIMPLE_SELL_BUTTON = "//button[normalize-space()='Sell']"
XPATH_CONFIRM_CASHOUT = "//button[contains(@class,'trading-button') and @data-color='green']"


def hay_boton_sell(driver):
    try:
        driver.find_element(By.XPATH, XPATH_SIMPLE_SELL_BUTTON)
        return True
    except:
        return False

def ejecutar_sell(driver):
    try:
        print("💥 Ejecutando SELL automático tras 15 minutos")

        sell_btn = WebDriverWait(driver, 5).until(
            EC.element_to_be_clickable((By.XPATH, XPATH_SIMPLE_SELL_BUTTON))
        )
        sell_btn.click()
        time.sleep(1)

        confirm_btn = WebDriverWait(driver, 5).until(
            EC.element_to_be_clickable((By.XPATH, XPATH_CONFIRM_CASHOUT))
        )
        confirm_btn.click()

        print("✅ SELL confirmado correctamente")
        time.sleep(2)
        return True

    except Exception as e:
        print(f"⚠️ Error durante el SELL: {e}")
        return False

def intentar_claim(driver):
    try:
        claim_btn = WebDriverWait(driver, 3).until(
            EC.element_to_be_clickable((By.XPATH, XPATH_CLAIM_BUTTON))
        )
        print("💰 Botón CLAIM encontrado → haciendo click")
        claim_btn.click()
        time.sleep(1)

        confirm_btn = WebDriverWait(driver, 5).until(
            EC.element_to_be_clickable((By.XPATH, XPATH_CLAIM_PROCEEDS))
        )
        confirm_btn.click()
        print("✅ Claim confirmado correctamente")

        time.sleep(2)
        return True

    except TimeoutException:
        # No había nada que reclamar
        print("ℹ️ No hay claims disponibles")
        return False

    except Exception as e:
        print(f"⚠️ Error durante el claim: {e}")
        return False


def main():
    options = Options()
    options.add_argument("--start-maximized")
    options.add_experimental_option("excludeSwitches", ["enable-automation"])
    options.add_experimental_option("useAutomationExtension", False)

    driver = webdriver.Chrome(
        service=Service(ChromeDriverManager().install()),
        options=options
    )

    driver.get("https://polymarket.com")
    print("🌐 Polymarket abierto")
    print("👉 Abre Polymarket, haz login y navega donde quieras")
    input("Cuando estés listo, pulsa ENTER para empezar el auto-claim...")
    sell_detected_at = None
    try:
        while True:
            print("\n🔎 Buscando claims...")
            claim_hecho = intentar_claim(driver)

            # Si hubo claim → resetear temporizador de SELL
            if claim_hecho:
                sell_detected_at = None

            # ---------- LÓGICA AUTO SELL ----------
            if hay_boton_sell(driver):
                if sell_detected_at is None:
                    sell_detected_at = time.time()
                    print("⚠️ Botón SELL detectado → empieza cuenta atrás (15 min)")
                else:
                    elapsed = time.time() - sell_detected_at
                    remaining = SELL_WAIT_SECONDS - elapsed

                    if remaining > 0:
                        mins = int(remaining // 60)
                        secs = int(remaining % 60)
                        print(f"⏳ SELL activo — quedan {mins}m {secs}s")
                    else:
                        print("⏰ Tiempo agotado → ejecutando SELL")
                        if ejecutar_sell(driver):
                            sell_detected_at = None

            else:
                # Si el botón SELL desaparece, cancelamos el contador
                if sell_detected_at is not None:
                    print("ℹ️ Botón SELL desapareció → contador reseteado")
                sell_detected_at = None

            print(f"🔄 Esperando {CHECK_INTERVAL}s y refrescando página...")
            time.sleep(CHECK_INTERVAL)
            driver.refresh()
            time.sleep(3)

    except KeyboardInterrupt:
        print("\n🛑 Script detenido por el usuario")
        driver.quit()


if __name__ == "__main__":
    main()
