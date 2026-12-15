# =====================================================================
# main.py  -  Raspberry Pi Pico + OV7670 (sin FIFO), 160x120
# Formato por defecto: YUV422 (nativo del sensor, 8 bits por canal)
# Comandos por USB (1 caracter, sin respuesta salvo el cuadro):
#   C           -> captura y envia "FRAME_START" + 38400 bytes
#   R + 2 hex   -> limite de brillo AEW (ej. "R50")
#   L           -> bloquear exposicion, ganancia y balance de blancos
#   U           -> volver a modo automatico
#   F + 0/1     -> formato: 0 = YUV422, 1 = RGB565 (reinicia la camara)
# IMPORTANTE: no uses print() aqui, corrompe los datos binarios.
# =====================================================================
import machine
import rp2
import time
import gc
import sys

ANCHO = 160
ALTO = 120
TOTAL_BYTES = ANCHO * ALTO * 2
TOTAL_WORDS = TOTAL_BYTES // 4

# ---------------------------------------------------------------------
# 1. RELOJ XCLK E I2C (SCCB)
# ---------------------------------------------------------------------
xclk = machine.PWM(machine.Pin(10))
xclk.freq(16000000)
xclk.duty_u16(32768)
time.sleep_ms(100)

i2c = machine.I2C(0, scl=machine.Pin(1), sda=machine.Pin(0), freq=100000)
OV7670_ADDR = 0x21


def escribir_reg(reg, val):
    for _ in range(3):
        try:
            i2c.writeto_mem(OV7670_ADDR, reg, bytes([val]))
            time.sleep_ms(2)
            return
        except OSError:
            time.sleep_ms(10)


# Registros comunes (escalado a QQVGA, ventana, exposicion, color).
REGISTROS = [
    
    (0x11, 0x00),  # CLKRC: Sin prescaler (doble de velocidad de reloj interno)
    (0x73, 0xF1),  # SCALING_PCLK_DIV: Divisor entre 2 en lugar de 4
    (0x3A, 0x04),  # TSLB
    (0x11, 0x01),  # CLKRC
    (0x8C, 0x00),  # RGB444 desactivado

    # Escalado QQVGA 160x120 (mismos valores que ya te funcionaron)
    (0x0C, 0x04),  # COM3: habilitar escalado
    (0x3E, 0x1A),  # COM14
    (0x70, 0x3A),  # SCALING_XSC
    (0x71, 0x35),  # SCALING_YSC
    (0x72, 0x22),  # SCALING_DCWCTR
    (0x73, 0xF2),  # SCALING_PCLK_DIV
    (0xA2, 0x02),  # SCALING_PCLK_DELAY

    # Ventana
    (0x17, 0x16), (0x18, 0x04), (0x32, 0xA4),
    (0x19, 0x02), (0x1A, 0x7A), (0x03, 0x0A),

    # Exposicion / ganancia
    (0x13, 0xE7),  # COM8: AGC, AWB y AEC activados
    (0x14, 0x18),  # COM9: ganancia maxima 4x
    (0x24, 0x50),  # AEW
    (0x25, 0x40),  # AEB
    (0x26, 0xC2),  # VPT
    (0x55, 0x00),  # BRIGHT
    (0x56, 0x40),  # CONTRAS

    # --- Mejoras de color ---
    (0x3D, 0xC0),  # COM13: gamma + ajuste UV automatico
    (0x41, 0x38),  # COM16: AWB gain, reduccion de ruido, edge
    (0xB0, 0x84),  # registro "reservado" necesario para colores correctos
    # Balance de blancos automatico
    (0x43, 0x14), (0x44, 0xF0), (0x45, 0x34), (0x46, 0x58),
    (0x47, 0x28), (0x48, 0x3A),
    (0x59, 0x88), (0x5A, 0x88), (0x5B, 0x44),
    (0x5C, 0x67), (0x5D, 0x49), (0x5E, 0x0E),
    (0x6A, 0x40),
    (0x6C, 0x0A), (0x6D, 0x55), (0x6E, 0x11), (0x6F, 0x9F),
    # Matriz de color
    (0x4F, 0xB3), (0x50, 0xB3), (0x51, 0x00),
    (0x52, 0x3D), (0x53, 0xA7), (0x54, 0xE4), (0x58, 0x9E),
]


def inicializar(rgb565=False):
    """Reinicia la camara y la configura en YUV422 o RGB565."""
    try:
        i2c.writeto_mem(OV7670_ADDR, 0x12, bytes([0x80]))
    except OSError:
        pass
    time.sleep_ms(200)
    if rgb565:
        escribir_reg(0x12, 0x04)  # COM7: RGB
        escribir_reg(0x40, 0xD0)  # COM15: RGB565, rango completo
    else:
        escribir_reg(0x12, 0x00)  # COM7: YUV
        escribir_reg(0x40, 0xC0)  # COM15: rango completo
    for reg, val in REGISTROS:
        escribir_reg(reg, val)
    time.sleep_ms(500)  # dejar que AEC/AWB se estabilicen


inicializar(False)

# ---------------------------------------------------------------------
# 2. PIO + DMA (igual que tu version que ya capturaba bien)
# ---------------------------------------------------------------------
pin_datos = machine.Pin(2)   # D0..D7 en GP2..GP9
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


gc.collect()
buffer = bytearray(TOTAL_BYTES)

sm = rp2.StateMachine(0, ov7670_captura, freq=125000000,
                      in_base=pin_datos, jmp_pin=pin_href)
dma = rp2.DMA()
control = dma.pack_ctrl(size=2, inc_read=False, inc_write=True,
                        treq_sel=4, high_pri=True)


def capturar_y_enviar():
    sm.active(0)
    sm.restart()
    # Vaciar datos viejos del FIFO para que el cuadro no salga desalineado
    while sm.rx_fifo():
        sm.get()
    dma.config(read=sm, write=buffer, count=TOTAL_WORDS,
               ctrl=control, trigger=False)

    inicio = time.ticks_ms()
    dma.active(1)
    sm.active(1)

    while dma.active():
        if time.ticks_diff(time.ticks_ms(), inicio) > 2000:
            break

    restantes = dma.count
    sm.active(0)
    if dma.active():
        dma.active(0)

    if restantes == 0:
        sys.stdout.buffer.write(b"FRAME_START")
        sys.stdout.buffer.write(buffer)


# ---------------------------------------------------------------------
# 3. BUCLE DE COMANDOS USB
# ---------------------------------------------------------------------
while True:
    cmd = sys.stdin.read(1)
    if cmd == "C":
        capturar_y_enviar()
    elif cmd == "R":
        try:
            v = int(sys.stdin.read(2), 16)
            escribir_reg(0x24, v)
            escribir_reg(0x25, max(10, v - 16))
        except ValueError:
            pass
    elif cmd == "L":
        escribir_reg(0x13, 0xE0)   # AGC, AWB y AEC apagados (imagen fija)
    elif cmd == "U":
        escribir_reg(0x13, 0xE7)   # automatico otra vez
    elif cmd == "F":
        inicializar(sys.stdin.read(1) == "1")