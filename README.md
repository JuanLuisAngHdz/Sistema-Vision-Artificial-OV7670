# Sistema de visión artificial con OV7670 y Raspberry Pi Pico

Sistema embebido que detecta formas geométricas y objetos sobre una
transportadora. Cuando identifica la pieza correcta, envía una señal "OK"
a la interfaz de la computadora.


## Hardware
- Raspberry Pi Pico
- Cámara OV7670
- Transportadora [motor / modelo]
- PC con interfaz de control

## Cómo funciona
Cámara OV7670 → captura en la Pico → procesamiento (formas/objetos)
→ resultado por [USB serial] → interfaz en PC → "OK" si detecta la pieza



## Resultados
- Resolución: [QQVGA/QVGA], velocidad:  fps
- Formas detectadas: [círculo, cuadrado, triángulo...]
- Precisión: [X de Y pruebas correctas]

## Cómo usarlo
1. Cargar `firmware/` a la Pico.
2. Ejecutar `software/interfaz.py` en la PC.
3. Colocar la pieza frente a la cámara.

## Autores
Juan Luis,(ITESHU) Ingeniería Mecatrónica
