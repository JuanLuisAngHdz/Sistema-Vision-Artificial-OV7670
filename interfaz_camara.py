import tkinter as tk
from tkinter import ttk, messagebox
import serial
import serial.tools.list_ports
import threading
import time
import cv2
import numpy as np
from PIL import Image, ImageTk
from ultralytics import YOLO

ANCHO = 160
ALTO = 120
TOTAL_BYTES = ANCHO * ALTO * 2

CLASES_ES = {
    "person": "Persona", "bicycle": "Bicicleta", "car": "Auto", "motorcycle": "Motocicleta",
    "airplane": "Avión", "bus": "Autobús", "train": "Tren", "truck": "Camión",
    "boat": "Barco", "traffic light": "Semáforo", "fire hydrant": "Hidrante",
    "stop sign": "Señal de Alto", "parking meter": "Parquímetro", "bench": "Banca",
    "bird": "Pájaro", "cat": "Gato", "dog": "Perro", "horse": "Caballo",
    "sheep": "Oveja", "cow": "Vaca", "elephant": "Elefante", "bear": "Oso",
    "zebra": "Cebra", "giraffe": "Jirafa", "backpack": "Mochila", "umbrella": "Paraguas",
    "handbag": "Bolso", "tie": "Corbata", "suitcase": "Maleta", "frisbee": "Frisbee",
    "skis": "Esquís", "snowboard": "Tabla de nieve", "sports ball": "Pelota / Balón",
    "kite": "Cometa", "baseball bat": "Bate", "baseball glove": "Guante",
    "skateboard": "Patineta", "surfboard": "Tabla de surf", "tennis racket": "Raqueta",
    "bottle": "Botella", "wine glass": "Copa", "cup": "Taza / Vaso", "fork": "Tenedor",
    "knife": "Cuchillo", "spoon": "Cuchara", "bowl": "Tazón / Plato hondo",
    "banana": "Plátano", "apple": "Manzana", "sandwich": "Sándwich", "orange": "Naranja",
    "broccoli": "Brócoli", "carrot": "Zanahoria", "hot dog": "Hot Dog", "pizza": "Pizza",
    "donut": "Dona", "cake": "Pastel", "chair": "Silla", "couch": "Sofá",
    "potted plant": "Planta / Maceta", "bed": "Cama", "dining table": "Mesa",
    "toilet": "Inodoro", "tv": "Pantalla / TV", "laptop": "Laptop", "mouse": "Mouse",
    "remote": "Control remoto", "keyboard": "Teclado", "cell phone": "Celular",
    "microwave": "Microondas", "oven": "Horno", "toaster": "Tostador", "sink": "Lavabo",
    "refrigerator": "Refrigerador", "book": "Libro", "clock": "Reloj", "vase": "Florero",
    "scissors": "Tijeras", "teddy bear": "Peluche", "hair drier": "Secadora",
    "toothbrush": "Cepillo de dientes"
}

class AppCamaraRapida:
    def __init__(self, root):
        self.root = root
        self.root.title("Visión Artificial Fluida (YOLOv8s + Formas) - OV7670 + Pico")
        self.root.geometry("900x580")
        self.root.configure(bg="#1e1e1e")

        self.ser = None
        self.corriendo = False
        self.alinear_byte = tk.BooleanVar(value=False)
        self.invertir_rb = tk.BooleanVar(value=True)
        self.activar_ia = tk.BooleanVar(value=True)
        self.activar_formas = tk.BooleanVar(value=True)
        self.mejorar_nitidez = tk.BooleanVar(value=True)

        # Variables compartidas entre el hilo de video y el hilo de IA
        self.ultimo_bgr = None
        self.cuadro_para_ia = None
        self.cajas_actuales = []   # [(x1, y1, x2, y2, texto, color_bgr, contorno)]
        self.reporte_actual = []
        self.lock = threading.Lock()

        self.crear_interfaz()
        self.actualizar_puertos()

        self.modelo = None
        threading.Thread(target=self.cargar_modelo, daemon=True).start()

    def cargar_modelo(self):
        self.root.after(0, lambda: self.lbl_estado.config(text="Cargando modelo rápido (YOLOv8s)..."))
        # yolov8s (Small) es ~3x más rápido que Medium y mucho más preciso que Nano
        self.modelo = YOLO("yolov8s.pt")
        self.root.after(0, lambda: self.lbl_estado.config(text="IA YOLOv8s Lista | Conecta tu Raspberry Pi Pico"))

    def crear_interfaz(self):
        frame_video = tk.Frame(self.root, bg="#111111", bd=2, relief="sunken")
        frame_video.place(x=15, y=15, width=484, height=364)

        self.lbl_video = tk.Label(frame_video, bg="#111111", text="Sin señal de cámara", fg="gray", font=("Arial", 12))
        self.lbl_video.pack(fill="both", expand=True)

        self.lbl_estado = tk.Label(self.root, text="Iniciando...",
                                   bg="#1e1e1e", fg="#00ffcc", font=("Consolas", 10))
        self.lbl_estado.place(x=15, y=390)

        panel = tk.Frame(self.root, bg="#2b2b2b", padx=15, pady=12)
        panel.place(x=515, y=15, width=370, height=545)

        tk.Label(panel, text="CONEXIÓN PICO", bg="#2b2b2b", fg="white", font=("Arial", 10, "bold")).pack(anchor="w")
        
        frame_com = tk.Frame(panel, bg="#2b2b2b")
        frame_com.pack(fill="x", pady=4)
        self.combo_puertos = ttk.Combobox(frame_com, width=15, state="readonly")
        self.combo_puertos.pack(side="left", padx=(0, 5))
        tk.Button(frame_com, text="↻", command=self.actualizar_puertos, width=3).pack(side="left")

        self.btn_conectar = tk.Button(panel, text="▶ Iniciar Video Fluido", bg="#28a745", fg="white",
                                      font=("Arial", 10, "bold"), command=self.toggle_conexion)
        self.btn_conectar.pack(fill="x", pady=6)

        ttk.Separator(panel, orient="horizontal").pack(fill="x", pady=6)

        tk.Label(panel, text="MOTORES DE RECONOCIMIENTO", bg="#2b2b2b", fg="white", font=("Arial", 10, "bold")).pack(anchor="w")

        tk.Checkbutton(panel, text="1. IA Objetos Reales (YOLOv8 Small Rápido)", variable=self.activar_ia,
                       bg="#2b2b2b", fg="#00ffcc", selectcolor="#1e1e1e", activebackground="#2b2b2b").pack(anchor="w", pady=2)

        tk.Checkbutton(panel, text="2. Detector Figuras Planas (Triángulo, Cuadrado, Círculo)", variable=self.activar_formas,
                       bg="#2b2b2b", fg="#ffd700", selectcolor="#1e1e1e", activebackground="#2b2b2b").pack(anchor="w", pady=2)

        tk.Checkbutton(panel, text="Filtro de Nitidez y Contraste", variable=self.mejorar_nitidez,
                       bg="#2b2b2b", fg="white", selectcolor="#1e1e1e", activebackground="#2b2b2b").pack(anchor="w", pady=2)

        frame_bytes = tk.Frame(panel, bg="#2b2b2b")
        frame_bytes.pack(fill="x", pady=2)
        tk.Checkbutton(frame_bytes, text="Alinear 1 byte", variable=self.alinear_byte,
                       bg="#2b2b2b", fg="#cccccc", selectcolor="#1e1e1e", activebackground="#2b2b2b").pack(side="left")
        tk.Checkbutton(frame_bytes, text="Invertir R/B", variable=self.invertir_rb,
                       bg="#2b2b2b", fg="#cccccc", selectcolor="#1e1e1e", activebackground="#2b2b2b").pack(side="left", padx=10)

        tk.Label(panel, text="Confianza mínima IA (%):", bg="#2b2b2b", fg="#cccccc").pack(anchor="w", pady=(6, 0))
        self.slider_conf = tk.Scale(panel, from_=15, to=80, orient="horizontal", bg="#2b2b2b", fg="white",
                                    highlightthickness=0)
        self.slider_conf.set(28)
        self.slider_conf.pack(fill="x")

        tk.Label(panel, text="Límite de Brillo Sensor (AEW):", bg="#2b2b2b", fg="#cccccc").pack(anchor="w", pady=(4, 0))
        self.slider_brillo = tk.Scale(panel, from_=20, to=150, orient="horizontal", bg="#2b2b2b", fg="white",
                                      highlightthickness=0, command=self.cambiar_brillo)
        self.slider_brillo.set(80)
        self.slider_brillo.pack(fill="x")

        ttk.Separator(panel, orient="horizontal").pack(fill="x", pady=6)

        tk.Label(panel, text="DETECCIONES EN PANTALLA:", bg="#2b2b2b", fg="white", font=("Arial", 10, "bold")).pack(anchor="w")
        self.txt_detecciones = tk.Text(panel, height=7, bg="#1e1e1e", fg="#00ff00", font=("Consolas", 9))
        self.txt_detecciones.pack(fill="x", pady=4)

        tk.Button(panel, text="📸 Guardar Foto BMP", bg="#007bff", fg="white",
                  command=self.guardar_foto).pack(fill="x", pady=4)

    def actualizar_puertos(self):
        puertos = [p.device for p in serial.tools.list_ports.comports()]
        self.combo_puertos["values"] = puertos
        if puertos:
            self.combo_puertos.current(0)

    def toggle_conexion(self):
        if not self.corriendo:
            puerto = self.combo_puertos.get()
            if not puerto:
                messagebox.showwarning("Aviso", "Selecciona un puerto COM primero.")
                return
            try:
                self.ser = serial.Serial(puerto, 115200, timeout=1.0)
                time.sleep(0.3)
                self.ser.reset_input_buffer()
                self.corriendo = True
                self.btn_conectar.config(text="⏹ Detener Video", bg="#dc3545")
                # Lanzar dos hilos independientes: uno solo para video y otro para IA
                threading.Thread(target=self.bucle_video, daemon=True).start()
                threading.Thread(target=self.bucle_inferencia, daemon=True).start()
            except Exception as e:
                messagebox.showerror("Error de conexión", f"No se pudo abrir {puerto}.\nCierra Thonny si está abierto.\n\n{e}")
        else:
            self.corriendo = False
            self.btn_conectar.config(text="▶ Iniciar Video Fluido", bg="#28a745")
            if self.ser and self.ser.is_open:
                self.ser.close()

    def cambiar_brillo(self, val):
        if self.ser and self.ser.is_open and self.corriendo:
            try:
                self.ser.write(b"R" + bytes([int(val)]))
            except Exception:
                pass

    def guardar_foto(self):
        if self.ultimo_bgr is not None:
            nombre = f"captura_{int(time.time())}.bmp"
            cv2.imwrite(nombre, self.ultimo_bgr)
            self.lbl_estado.config(text=f"Foto guardada como {nombre}")

    def mejorar_imagen(self, img_bgr):
        lab = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2LAB)
        l, a, b = cv2.split(lab)
        clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(4, 4))
        l = clahe.apply(l)
        mejorada = cv2.cvtColor(cv2.merge((l, a, b)), cv2.COLOR_LAB2BGR)
        kernel_nitidez = np.array([[0, -1, 0], [-1, 5, -1], [0, -1, 0]])
        return cv2.filter2D(mejorada, -1, kernel_nitidez)

    def detectar_formas_planas(self, img_escalada):
        gris = cv2.cvtColor(img_escalada, cv2.COLOR_BGR2GRAY)
        suave = cv2.GaussianBlur(gris, (7, 7), 0)
        _, binaria = cv2.threshold(suave, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)

        kernel = np.ones((5, 5), np.uint8)
        binaria = cv2.morphologyEx(binaria, cv2.MORPH_CLOSE, kernel)
        binaria = cv2.morphologyEx(binaria, cv2.MORPH_OPEN, kernel)

        contornos, _ = cv2.findContours(binaria, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        cajas = []
        reporte = []
        area_total = img_escalada.shape[0] * img_escalada.shape[1]

        for cnt in contornos:
            area = cv2.contourArea(cnt)
            if (area_total * 0.03) < area < (area_total * 0.70):
                perimetro = cv2.arcLength(cnt, True)
                if perimetro == 0:
                    continue
                approx = cv2.approxPolyDP(cnt, 0.04 * perimetro, True)
                vertices = len(approx)

                nombre_forma = None
                if vertices == 3:
                    nombre_forma = "Triángulo (Figura)"
                elif vertices == 4:
                    x, y, w, h = cv2.boundingRect(approx)
                    prop = float(w) / float(h)
                    nombre_forma = "Cuadrado (Figura)" if 0.80 <= prop <= 1.20 else "Rectángulo (Figura)"
                else:
                    circularidad = (4 * np.pi * area) / (perimetro * perimetro)
                    if circularidad >= 0.74:
                        nombre_forma = "Círculo (Figura)"

                if nombre_forma:
                    x, y, w, h = cv2.boundingRect(cnt)
                    cajas.append((x, y, x + w, y + h, nombre_forma, (0, 215, 255), approx))
                    reporte.append(f"◆ {nombre_forma}")

        return cajas, reporte

    def bucle_inferencia(self):
        """Hilo independiente para IA y formas: nunca frena los FPS del video."""
        while self.corriendo:
            with self.lock:
                frame = self.cuadro_para_ia.copy() if self.cuadro_para_ia is not None else None

            if frame is None:
                time.sleep(0.02)
                continue

            nuevas_cajas = []
            nuevo_reporte = []

            if self.activar_ia.get() and self.modelo is not None:
                confianza = self.slider_conf.get() / 100.0
                # imgsz=320 es 4 veces más rápido que 640 y sobra para 160x120
                resultados = self.modelo.predict(frame, conf=confianza, imgsz=320, verbose=False)
                for r in resultados:
                    for box in r.boxes:
                        x1, y1, x2, y2 = map(int, box.xyxy[0])
                        cls_id = int(box.cls[0])
                        prob = float(box.conf[0]) * 100
                        nombre_en = self.modelo.names[cls_id]
                        nombre_es = CLASES_ES.get(nombre_en, nombre_en.capitalize())
                        etiqueta = f"{nombre_es} ({prob:.0f}%)"
                        nuevas_cajas.append((x1, y1, x2, y2, etiqueta, (0, 255, 0), None))
                        nuevo_reporte.append(f"● {nombre_es:<18} | {prob:.0f}%")

            if self.activar_formas.get() and len(nuevas_cajas) == 0:
                cajas_f, rep_f = self.detectar_formas_planas(frame)
                nuevas_cajas.extend(cajas_f)
                nuevo_reporte.extend(rep_f)

            with self.lock:
                self.cajas_actuales = nuevas_cajas
                self.reporte_actual = nuevo_reporte

            time.sleep(0.01)

    def bucle_video(self):
        """Hilo dedicado exclusivamente a leer USB y dibujar a máxima velocidad."""
        while self.corriendo and self.ser and self.ser.is_open:
            try:
                t0 = time.time()
                self.ser.write(b"C")

                encabezado = self.ser.read_until(b"FRAME_START")
                if not encabezado.endswith(b"FRAME_START"):
                    continue

                datos = self.ser.read(TOTAL_BYTES)
                if len(datos) != TOTAL_BYTES:
                    continue

                if self.alinear_byte.get():
                    datos = datos[1:] + b"\x00"

                pixeles = np.frombuffer(datos, dtype=">u2").reshape((ALTO, ANCHO))
                r = (((pixeles >> 11) & 0x1F) * 255 // 31).astype(np.uint8)
                g = (((pixeles >> 5) & 0x3F) * 255 // 63).astype(np.uint8)
                b = ((pixeles & 0x1F) * 255 // 31).astype(np.uint8)

                img_bgr = np.dstack((r, g, b)) if self.invertir_rb.get() else np.dstack((b, g, r))
                self.ultimo_bgr = img_bgr.copy()

                # INTER_LINEAR es mucho más rápido que INTER_CUBIC
                vista = cv2.resize(img_bgr, (ANCHO * 3, ALTO * 3), interpolation=cv2.INTER_LINEAR)
                if self.mejorar_nitidez.get():
                    vista = self.mejorar_imagen(vista)

                with self.lock:
                    self.cuadro_para_ia = vista.copy()
                    cajas = list(self.cajas_actuales)
                    reporte = list(self.reporte_actual)

                # Dibujar las últimas detecciones sobre el video fluido
                for (x1, y1, x2, y2, etiqueta, color, approx) in cajas:
                    if approx is not None:
                        cv2.drawContours(vista, [approx], -1, color, 2)
                        cv2.putText(vista, etiqueta, (x1, max(20, y1 - 8)),
                                    cv2.FONT_HERSHEY_SIMPLEX, 0.55, color, 2)
                    else:
                        cv2.rectangle(vista, (x1, y1), (x2, y2), color, 2)
                        cv2.rectangle(vista, (x1, max(0, y1 - 24)), (x1 + len(etiqueta) * 10, y1), color, -1)
                        cv2.putText(vista, etiqueta, (x1 + 4, max(16, y1 - 6)),
                                    cv2.FONT_HERSHEY_SIMPLEX, 0.55, (0, 0, 0), 2)

                vista_rgb = cv2.cvtColor(vista, cv2.COLOR_BGR2RGB)
                img_tk = ImageTk.PhotoImage(Image.fromarray(vista_rgb))

                fps = 1.0 / max(0.001, (time.time() - t0))
                self.root.after(0, self.actualizar_ui, img_tk, fps, reporte)

            except Exception:
                time.sleep(0.05)

    def actualizar_ui(self, img_tk, fps, reporte):
        self.lbl_video.configure(image=img_tk, text="")
        self.lbl_video.image = img_tk
        self.lbl_estado.config(text=f"Conectado | {fps:.1f} FPS | Video Fluido + IA Asíncrona")
        self.txt_detecciones.delete("1.0", tk.END)
        if reporte:
            self.txt_detecciones.insert(tk.END, "\n".join(reporte))
        else:
            self.txt_detecciones.insert(tk.END, "Apunta a un objeto real o figura impresa...")

if __name__ == "__main__":
    root = tk.Tk()
    app = AppCamaraRapida(root)
    root.mainloop()