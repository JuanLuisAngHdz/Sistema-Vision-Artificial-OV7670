import machine
import rp2
import time
import gc

# =========================================
# 1. PARAMETROS
# =========================================
ANCHO = 160
ALTO = 120
BYTES_LINEA = ANCHO * 2
TOTAL_BYTES = BYTES_LINEA * ALTO
TOTAL_WORDS = TOTAL_BYTES // 4
TIEMPO_MAXIMO = 5000

# =========================================
# 2. RELOJ XCLK Y CONFIGURACION I2C (SCCB)
# =========================================
xclk = machine.PWM(machine.Pin(10))
xclk.freq(10000000)
xclk.duty_u16(32768)
time.sleep_ms(100)

i2c = machine.I2C(0, scl=machine.Pin(1), sda=machine.Pin(0), freq=100000)
OV7670_ADDR = 0x21

def escribir_reg(reg, val):
    for intento in range(3):
        try:
            i2c.writeto_mem(OV7670_ADDR, reg, bytes([val]))
            time.sleep_ms(5)
            return
        except OSError:
            time.sleep_ms(20)
    raise OSError(f"Fallo al escribir registro {hex(reg)}")

print("Configurando OV7670 via SCCB...")

# Reset de registros (ignorar EIO si la camara se reinicia antes del ACK)
try:
    i2c.writeto_mem(OV7670_ADDR, 0x12, bytes([0x80]))
except OSError:
    pass
time.sleep_ms(200)

# Registros esenciales para QQVGA (160x120) y RGB565
registros = [
    (0x12, 0x04),  # COM7: Salida RGB
    (0x40, 0xD0),  # COM15: Rango completo 00-FF, RGB565
    (0x8C, 0x00),  # RGB444: Deshabilitado
    (0x11, 0x01),  # CLKRC: Prescaler reloj interno
    (0x3A, 0x04),  # TSLB: Orden de bytes normal

    # Escalado QQVGA (160x120)
    (0x0C, 0x04),  # COM3: Habilitar escalado
    (0x3E, 0x1A),  # COM14: Escalado manual PCLK dividido por 4
    (0x70, 0x3A),  # SCALING_XSC
    (0x71, 0x35),  # SCALING_YSC
    (0x72, 0x22),  # SCALING_DCWCTR: Downsample por 4
    (0x73, 0xF2),  # SCALING_PCLK_DIV: Divisor reloj para QQVGA
    (0xA2, 0x02),  # SCALING_PCLK_DELAY

    # Ventana de sincronizacion exacta
    (0x17, 0x16),  # HSTART
    (0x18, 0x04),  # HSTOP
    (0x32, 0xA4),  # HREF
    (0x19, 0x02),  # VSTRT
    (0x1A, 0x7A),  # VSTOP
    (0x03, 0x0A),  # VREF

    # Control de brillo, ganancia y balance de blancos (sin duplicados)
    (0x13, 0xE7),  # COM8: AGC, AWB y AEC activados
    (0x14, 0x18),  # COM9: Ganancia maxima AGC 4x
    (0x00, 0x00),  # GAIN: Ganancia inicial
    (0x10, 0x00),  # AECH: Exposicion inicial
    (0x24, 0x50),  # AEW: Limite superior de brillo (reducido para no quemar blancos)
    (0x25, 0x40),  # AEB: Limite inferior de brillo
    (0x26, 0xC2),  # VPT: Region rapida AEC/AGC
    (0x55, 0x00),  # BRIGHT: Brillo neutro
    (0x56, 0x40),  # CONTRAS: Contraste normal
    (0x6F, 0x9F),  # AWBCTR0: Balance de blancos automatico

    # Matriz de color neutra para RGB565
    (0x4F, 0x80),  # MTX1
    (0x50, 0x80),  # MTX2
    (0x51, 0x00),  # MTX3
    (0x52, 0x22),  # MTX4
    (0x53, 0x5E),  # MTX5
    (0x54, 0x80),  # MTX6
    (0x58, 0x9E),  # MTXS
]

for reg, val in registros:
    escribir_reg(reg, val)

# Pausa clave para que la camara estabilice luz y color antes de capturar
time.sleep_ms(500)

print("Camara configurada en 160x120 RGB565")

# =========================================
# 3. PINES Y PROGRAMA PIO
# =========================================
pin_datos = machine.Pin(2)   # D0 a D7 en GP2..GP9
pin_pclk = machine.Pin(11)
pin_href = machine.Pin(12)
pin_vsync = machine.Pin(13)

@rp2.asm_pio(
    in_shiftdir=rp2.PIO.SHIFT_RIGHT,
    autopush=True,
    push_thresh=32,
    fifo_join=rp2.PIO.JOIN_RX
)
def ov7670_captura():
    wait(1, gpio, 13)
    wait(0, gpio, 13)
    wait(1, gpio, 12)
    label("pixel")
    wait(1, gpio, 11)
    in_(pins, 8)
    wait(0, gpio, 11)
    jmp(pin, "pixel")
    wait(1, gpio, 12)
    jmp("pixel")

# =========================================
# 4. MEMORIA, PIO Y DMA
# =========================================
gc.collect()
buffer = bytearray(TOTAL_BYTES)

sm = rp2.StateMachine(
    0,
    ov7670_captura,
    freq=125000000,
    in_base=pin_datos,
    jmp_pin=pin_href
)
sm.active(0)
sm.restart()

dma = rp2.DMA()
control = dma.pack_ctrl(
    size=2,
    inc_read=False,
    inc_write=True,
    treq_sel=4,
    high_pri=True
)

dma.config(
    read=sm,
    write=buffer,
    count=TOTAL_WORDS,
    ctrl=control,
    trigger=False
)

# =========================================
# 5. CAPTURA Y GUARDADO
# =========================================
inicio = time.ticks_ms()
dma.active(1)
sm.active(1)

while dma.active():
    if time.ticks_diff(time.ticks_ms(), inicio) > TIEMPO_MAXIMO:
        break

restantes = dma.count
sm.active(0)
if dma.active():
    dma.active(0)

print("Transferencias restantes:", restantes)
print("Tiempo:", time.ticks_diff(time.ticks_ms(), inicio), "ms")

if restantes == 0:
    with open("captura.rgb", "wb") as archivo:
        archivo.write(buffer)
    print("Archivo guardado: captura.rgb (", len(buffer), "bytes)")
else:
    print("CAPTURA INCOMPLETA")