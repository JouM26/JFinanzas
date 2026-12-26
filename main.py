import flet as ft
import datetime
import os

# Importar módulos locales
from database import Database
from utils import (
    get_persistent_db_path,
    es_android,
    obtener_colores,
    EXCEL_DISPONIBLE,
    CATEGORIAS,
    COLORES_CATEGORIAS,
    MESES_NOMBRES,
    MESES_CORTOS,
    ONBOARDING_PAGES,
    crear_pdf_respaldo,
)

# Importar exportar_movimientos_a_excel solo si está disponible
if EXCEL_DISPONIBLE:
    from utils import exportar_movimientos_a_excel
else:
    def exportar_movimientos_a_excel(*args, **kwargs):
        return False, "Excel no disponible"


# --- Interfaz Gráfica (Flet) ---
def main(page: ft.Page):
    def normalizar_texto_importe(valor):
        """Quita separadores visuales antes de convertir un importe a número."""
        return (valor or "").replace(",", "").replace(" ", "").strip()

    def formatear_texto_importe(valor):
        valor = str(valor if valor is not None else "").replace(",", "").replace(" ", "")
        negativo = valor.startswith("-")
        if negativo:
            valor = valor[1:]
        digitos, separador, decimales = valor.partition(".")
        digitos = "".join(caracter for caracter in digitos if caracter.isdigit())
        decimales = "".join(caracter for caracter in decimales if caracter.isdigit())
        if not digitos and not decimales:
            return "-" if negativo else ""
        entero = f"{int(digitos):,}" if digitos else "0"
        resultado = ("-" if negativo else "") + entero
        if separador:
            resultado += "." + decimales
        return resultado

    def formatear_campo_importe(e):
        e.control.value = formatear_texto_importe(e.control.value)
        # Flet necesita enviar el valor reformateado al control para mostrar
        # los separadores mientras se escribe.
        try:
            e.control.update()
        except Exception:
            page.update()

    # Configuración básica
    page.title = "Mis Finanzas"
    page.padding = 0
    page.theme_mode = ft.ThemeMode.LIGHT
    page.bgcolor = "white"
    
    # Inicializar base de datos
    db = None
    try:
        db_path = "finanzas.db"
        try:
            db_path = get_persistent_db_path()
        except:
            pass
        db = Database(db_path)
        
        # Aplicar tema guardado
        try:
            tema_guardado = db.obtener_tema()
            if tema_guardado == "dark":
                page.theme_mode = ft.ThemeMode.DARK
        except:
            pass
            
    except Exception as e:
        page.add(ft.Text(f"Error: {e}", color="red"))
        page.update()
        return
    # Colores según tema - usando la función de utils.py
    def get_colores():
        es_oscuro = page.theme_mode == ft.ThemeMode.DARK
        return obtener_colores(es_oscuro)

    def aplicar_texto_blanco_modo_oscuro():
        """Fuerza texto legible en blanco en controles visibles del tema oscuro."""
        if page.theme_mode != ft.ThemeMode.DARK:
            return

        visitados = set()
        clases_boton = tuple(
            clase for nombre in ("ElevatedButton", "TextButton", "OutlinedButton", "FilledButton")
            if (clase := getattr(ft, nombre, None)) is not None
        )
        atributos_hijos = (
            "controls", "content", "leading", "title", "subtitle", "actions",
            "bottom", "trailing", "navigation_bar", "appbar", "floating_action_button",
        )

        def recorrer(valor):
            if valor is None or isinstance(valor, (str, bytes, int, float, bool)):
                return
            if isinstance(valor, (list, tuple, set)):
                for elemento in valor:
                    recorrer(elemento)
                return
            identidad = id(valor)
            if identidad in visitados:
                return
            visitados.add(identidad)

            if isinstance(valor, ft.Text):
                valor.color = "#FFFFFF"
            elif isinstance(valor, ft.TextField):
                valor.color = "#FFFFFF"
                valor.label_style = ft.TextStyle(color="#FFFFFF")
                valor.hint_style = ft.TextStyle(color="#FFFFFF")
            elif isinstance(valor, ft.Dropdown):
                valor.color = "#FFFFFF"
                valor.label_style = ft.TextStyle(color="#FFFFFF")
                valor.text_style = ft.TextStyle(color="#FFFFFF")
            else:
                if clases_boton and isinstance(valor, clases_boton):
                    valor.color = "#FFFFFF"

            for atributo in atributos_hijos:
                try:
                    recorrer(getattr(valor, atributo, None))
                except (AttributeError, TypeError):
                    continue

        recorrer(page.controls)
        recorrer(page.overlay)
        for raiz in (page.appbar, page.navigation_bar, page.floating_action_button):
            recorrer(raiz)
    
    colores = get_colores()
    page.bgcolor = colores["fondo"]
    
    # Estado para navegación
    vista_actual = "inicio"
    app_desbloqueada = [False]  # Usar lista para poder modificar en funciones anidadas
    ultima_transferencia = [None]
    
    # =====================================================
    # PANTALLA DE PIN / ONBOARDING
    # =====================================================
    
    contenedor_login = ft.Container(expand=True, visible=True)
    contenedor_app = ft.Container(expand=True, visible=False)
    
    # Campos para PIN
    pin_inputs = []
    for i in range(4):
        pin_inputs.append(ft.TextField(
            width=50,
            height=60,
            text_align=ft.TextAlign.CENTER,
            keyboard_type=ft.KeyboardType.NUMBER,
            max_length=1,
            text_size=24,
            border_radius=10,
            color=colores["texto"],
            bgcolor=colores["tarjeta"],
            border_color=colores["borde"],
            focused_border_color=colores["azul"],
            password=True,
            on_change=lambda e, idx=i: manejar_pin_input(e, idx)
        ))

    fila_pin_inputs = ft.Row(pin_inputs, alignment=ft.MainAxisAlignment.CENTER, spacing=10)
    pin_pendiente = [None]
    dropdown_pregunta_pin = ft.Dropdown(
        label="Pregunta de seguridad",
        options=[ft.dropdown.Option(q) for q in (
            "¿Cuál era el nombre de tu primera mascota?",
            "¿En qué ciudad naciste?",
            "¿Cuál era el apodo de tu infancia?",
            "¿Cuál es el segundo nombre de tu madre?",
        )], width=300,
    )
    input_respuesta_pin = ft.TextField(label="Respuesta", width=300)
    txt_pregunta_recuperacion = ft.Text("", size=16, text_align=ft.TextAlign.CENTER)
    input_respuesta_recuperacion = ft.TextField(label="Respuesta de seguridad", width=300)
    fila_pin_inputs.visible = True
    bloque_pregunta_pin = ft.Column([
        dropdown_pregunta_pin, input_respuesta_pin,
        ft.ElevatedButton("Guardar PIN y pregunta", on_click=lambda e: guardar_pin_con_pregunta(e)),
    ], horizontal_alignment=ft.CrossAxisAlignment.CENTER, visible=False)
    bloque_recuperacion_pin = ft.Column([
        txt_pregunta_recuperacion, input_respuesta_recuperacion,
        ft.ElevatedButton("Verificar respuesta", on_click=lambda e: verificar_recuperacion_pin(e)),
        ft.TextButton("Restaurar respaldo JSON", on_click=lambda e: picker_recuperar_pin.pick_files(
            allowed_extensions=["json"], dialog_title="Selecciona tu respaldo JSON",
            file_type=ft.FilePickerFileType.CUSTOM,
        )),
    ], horizontal_alignment=ft.CrossAxisAlignment.CENTER, visible=False)

    input_pin_actual_cambio = ft.TextField(
        label="PIN actual", password=True, can_reveal_password=True,
        keyboard_type=ft.KeyboardType.NUMBER, max_length=4, width=260,
        color=colores["texto"], bgcolor=colores["input_bg"],
        border_color=colores["input_border"], focused_border_color=colores["azul"],
    )
    input_pin_nuevo_cambio = ft.TextField(
        label="PIN nuevo (4 dígitos)", password=True, can_reveal_password=True,
        keyboard_type=ft.KeyboardType.NUMBER, max_length=4, width=260,
        color=colores["texto"], bgcolor=colores["input_bg"],
        border_color=colores["input_border"], focused_border_color=colores["azul"],
    )
    dropdown_pregunta_cambio_pin = ft.Dropdown(
        label="Pregunta de recuperación",
        options=[ft.dropdown.Option(q) for q in (
            "¿Cuál era el nombre de tu primera mascota?",
            "¿En qué ciudad naciste?",
            "¿Cuál era el apodo de tu infancia?",
            "¿Cuál es el segundo nombre de tu madre?",
        )], width=300, visible=not db.tiene_pregunta_seguridad(),
        color=colores["texto"], bgcolor=colores["input_bg"],
        border_color=colores["input_border"], focused_border_color=colores["azul"],
    )
    input_respuesta_cambio_pin = ft.TextField(
        label="Respuesta de recuperación", width=300,
        visible=not db.tiene_pregunta_seguridad(),
        color=colores["texto"], bgcolor=colores["input_bg"],
        border_color=colores["input_border"], focused_border_color=colores["azul"],
    )

    def confirmar_cambio_pin(e):
        pin_actual = input_pin_actual_cambio.value or ""
        pin_nuevo = input_pin_nuevo_cambio.value or ""
        input_pin_actual_cambio.error_text = None
        input_pin_nuevo_cambio.error_text = None
        if len(pin_actual) != 4 or not pin_actual.isdigit():
            input_pin_actual_cambio.error_text = "Ingresa tu PIN actual de 4 dígitos."
        elif not db.verificar_pin(pin_actual):
            input_pin_actual_cambio.error_text = "PIN actual incorrecto."
        elif len(pin_nuevo) != 4 or not pin_nuevo.isdigit():
            input_pin_nuevo_cambio.error_text = "El nuevo PIN debe tener 4 dígitos."
        elif not db.tiene_pregunta_seguridad() and (
            not dropdown_pregunta_cambio_pin.value or not (input_respuesta_cambio_pin.value or "").strip()
        ):
            dropdown_pregunta_cambio_pin.error_text = "Elige una pregunta de recuperación."
            input_respuesta_cambio_pin.error_text = "Ingresa la respuesta."
        elif not (
            db.guardar_pin_y_pregunta(pin_nuevo, dropdown_pregunta_cambio_pin.value, input_respuesta_cambio_pin.value)
            if not db.tiene_pregunta_seguridad() else db.guardar_pin(pin_nuevo)
        ):
            input_pin_nuevo_cambio.error_text = "No se pudo guardar el nuevo PIN."
        else:
            bottom_sheet_cambiar_pin.open = False
            page.show_snack_bar(ft.SnackBar(content=ft.Text("✅ PIN cambiado correctamente."), bgcolor=colores["verde"], duration=6000))
        page.update()
    
    txt_pin_mensaje = ft.Text("", color="red", size=14, text_align=ft.TextAlign.CENTER)
    txt_pin_titulo = ft.Text("Ingresa tu PIN", size=24, weight=ft.FontWeight.BOLD, text_align=ft.TextAlign.CENTER)
    txt_pin_instruccion = ft.Text("Ingresa 4 dígitos", size=14, color=colores["texto_secundario"])
    
    def manejar_pin_input(e, idx):
        """Maneja la entrada de PIN y pasa al siguiente campo"""
        if e.control.value and idx < 3:
            pin_inputs[idx + 1].focus()
        
        # Si es el último dígito, verificar PIN
        if idx == 3 and e.control.value:
            pin_completo = "".join([p.value for p in pin_inputs])
            if len(pin_completo) == 4:
                verificar_pin_ingresado(pin_completo)
    
    def verificar_pin_ingresado(pin):
        """Verifica el PIN ingresado"""
        if db.tiene_pin():
            if db.verificar_pin(pin):
                desbloquear_app()
            else:
                txt_pin_mensaje.value = "❌ PIN incorrecto"
                limpiar_pin()
                page.update()
        else:
            # Es nuevo: pedir que configure su pregunta de recuperación.
            guardar_nuevo_pin(pin)
    
    def guardar_nuevo_pin(pin):
        """Solicita pregunta de seguridad antes de guardar el PIN inicial."""
        if len(pin) != 4 or not pin.isdigit():
            txt_pin_mensaje.value = "El PIN debe tener 4 dígitos numéricos."
            limpiar_pin()
            page.update()
            return

        pin_pendiente[0] = pin
        fila_pin_inputs.visible = False
        bloque_pregunta_pin.visible = True
        txt_pin_titulo.value = "Configura recuperación del PIN"
        txt_pin_instruccion.value = "Elige una pregunta y recuerda la respuesta; la necesitarás si olvidas el PIN."
        txt_pin_mensaje.value = ""
        page.update()

    def guardar_pin_con_pregunta(e):
        if not pin_pendiente[0]:
            return
        if not dropdown_pregunta_pin.value or not (input_respuesta_pin.value or "").strip():
            txt_pin_mensaje.value = "Selecciona una pregunta e ingresa su respuesta."
            page.update()
            return
        if db.guardar_pin_y_pregunta(pin_pendiente[0], dropdown_pregunta_pin.value, input_respuesta_pin.value):
            pin_pendiente[0] = None
            bloque_pregunta_pin.visible = False
            txt_pin_mensaje.value = "✅ PIN y pregunta de recuperación guardados."
            desbloquear_app()
        else:
            txt_pin_mensaje.value = "No se pudo guardar. Revisa los datos e inténtalo de nuevo."
            page.update()

    def iniciar_recuperacion_pin(e):
        if db.tiene_pregunta_seguridad():
            txt_pregunta_recuperacion.value = db.obtener_pregunta_seguridad() or ""
            fila_pin_inputs.visible = False
            bloque_pregunta_pin.visible = False
            bloque_recuperacion_pin.visible = True
            txt_pin_mensaje.value = ""
            txt_pin_titulo.value = "Recuperar PIN"
            txt_pin_instruccion.value = "Responde tu pregunta de seguridad para crear uno nuevo."
            input_respuesta_recuperacion.value = ""
            page.update()
        else:
            picker_recuperar_pin.pick_files(
                allowed_extensions=["json"],
                dialog_title="Selecciona tu respaldo JSON",
                file_type=ft.FilePickerFileType.CUSTOM,
                with_data=True,
            )

    def verificar_recuperacion_pin(e):
        pregunta = db.obtener_pregunta_seguridad()
        if db.verificar_respuesta_seguridad(pregunta, input_respuesta_recuperacion.value):
            if db.borrar_pin():
                bloque_recuperacion_pin.visible = False
                fila_pin_inputs.visible = True
                btn_recuperar_pin.visible = False
                btn_saltar_pin.visible = False
                txt_pin_titulo.value = "Crea un nuevo PIN"
                txt_pin_instruccion.value = "Respuesta correcta. Ingresa un nuevo PIN de 4 dígitos."
                txt_pin_mensaje.value = "✅ Respuesta verificada. Configura tu nuevo PIN y pregunta."
                limpiar_pin()
            else:
                txt_pin_mensaje.value = "No se pudo restablecer el PIN."
            page.update()
        else:
            txt_pin_mensaje.value = "Respuesta incorrecta. Inténtalo nuevamente o restaura un respaldo."
            page.update()
    
    def limpiar_pin():
        """Limpia los campos de PIN"""
        for p in pin_inputs:
            p.value = ""
        pin_inputs[0].focus()
    
    def desbloquear_app():
        """Desbloquea la app y muestra la pantalla principal"""
        app_desbloqueada[0] = True
        contenedor_login.visible = False
        contenedor_app.visible = True
        
        # Si es primera vez, mostrar onboarding
        if db.es_primera_vez():
            mostrar_onboarding()
        else:
            actualizar_vista()
        
        page.update()

    def restaurar_desde_respaldo_pin(e: ft.FilePickerResultEvent):
        """Restaura los datos de un respaldo JSON y permite crear un PIN nuevo."""
        if not e.files:
            return
        try:
            seleccionado = e.files[0]
            contenido = getattr(seleccionado, "bytes", None)
            if contenido is not None:
                respaldo = contenido.decode("utf-8-sig") if isinstance(contenido, bytes) else str(contenido)
            elif seleccionado.path:
                with open(seleccionado.path, "r", encoding="utf-8-sig") as archivo:
                    respaldo = archivo.read()
            else:
                raise ValueError("El selector no entregó acceso al archivo. Intenta elegir el JSON nuevamente.")
            if not db.importar_datos(respaldo):
                raise ValueError("El archivo no es un respaldo válido de Mis Finanzas.")
            if not db.borrar_pin():
                raise ValueError("No se pudo reiniciar el PIN.")
            db.completar_onboarding()
            bloque_recuperacion_pin.visible = False
            bloque_pregunta_pin.visible = False
            fila_pin_inputs.visible = True
            txt_pin_titulo.value = "Crea un nuevo PIN"
            txt_pin_instruccion.value = "Respaldo restaurado. Ingresa un PIN nuevo de 4 dígitos."
            txt_pin_mensaje.value = ""
            btn_recuperar_pin.visible = False
            btn_saltar_pin.visible = False
            limpiar_pin()
            page.show_snack_bar(ft.SnackBar(content=ft.Text("Datos restaurados. Ahora configura tu nuevo PIN."), bgcolor=colores["verde"]))
            page.update()
        except Exception as ex:
            txt_pin_mensaje.value = f"No se pudo restaurar el respaldo: {ex}"
            page.update()

    picker_recuperar_pin = ft.FilePicker(on_result=restaurar_desde_respaldo_pin)

    def saltar_pin():
        """Permite saltar el PIN (solo si no hay PIN configurado)"""
        if not db.tiene_pin():
            desbloquear_app()
    
    # En una instalación nueva se debe crear un PIN antes de continuar.
    # Se conserva la opción para instalaciones anteriores que ya completaron
    # el onboarding y nunca configuraron un PIN.
    btn_saltar_pin = ft.TextButton(
        "Continuar sin PIN",
        on_click=lambda e: saltar_pin(),
        visible=not db.tiene_pin() and not db.es_primera_vez()
    )

    btn_recuperar_pin = ft.TextButton(
        "Restaurar respaldo o recuperar PIN",
        on_click=iniciar_recuperacion_pin,
        visible=True,
    )
    
    # =====================================================
    # PANTALLA DE ONBOARDING
    # =====================================================
    
    onboarding_index = [0]
    
    onboarding_pages = [
        {
            "icono": "account_balance_wallet",
            "titulo": "¡Bienvenido a Mis Finanzas!",
            "descripcion": "Tu asistente personal para controlar ingresos, gastos y alcanzar tus metas financieras.",
            "color": "blue"
        },
        {
            "icono": "trending_up",
            "titulo": "Controla tus Movimientos",
            "descripcion": "Registra fácilmente todos tus ingresos y gastos. Categoriza y mantén un historial completo.",
            "color": "green"
        },
        {
            "icono": "subscriptions",
            "titulo": "Gestiona Suscripciones",
            "descripcion": "Nunca pierdas de vista tus pagos recurrentes como Netflix, Spotify y más.",
            "color": "orange"
        },
        {
            "icono": "savings",
            "titulo": "Alcanza tus Metas",
            "descripcion": "Crea metas de ahorro y visualiza tu progreso. ¡Cada peso cuenta!",
            "color": "teal"
        },
        {
            "icono": "pie_chart",
            "titulo": "Visualiza tus Finanzas",
            "descripcion": "Gráficos y reportes para entender mejor cómo gastas tu dinero.",
            "color": "purple"
        }
    ]
    
    contenedor_onboarding = ft.Container(visible=False, expand=True)
    
    def crear_pagina_onboarding(index):
        """Crea una página del onboarding"""
        p = onboarding_pages[index]
        return ft.Container(
            content=ft.Column([
                ft.Container(height=50),
                ft.Icon(p["icono"], size=120, color=p["color"]),
                ft.Container(height=30),
                ft.Text(p["titulo"], size=28, weight=ft.FontWeight.BOLD, text_align=ft.TextAlign.CENTER),
                ft.Container(height=20),
                ft.Text(p["descripcion"], size=16, text_align=ft.TextAlign.CENTER, color="grey600"),
                ft.Container(height=50),
                # Indicadores de página
                ft.Row(
                    [ft.Container(
                        width=10 if i != index else 30,
                        height=10,
                        border_radius=5,
                        bgcolor=p["color"] if i == index else "grey300"
                    ) for i in range(len(onboarding_pages))],
                    alignment=ft.MainAxisAlignment.CENTER,
                    spacing=5
                ),
                ft.Container(height=30),
                ft.Row([
                    ft.TextButton("Saltar", on_click=lambda e: finalizar_onboarding()) if index < len(onboarding_pages) - 1 else ft.Container(),
                    ft.ElevatedButton(
                        "Siguiente" if index < len(onboarding_pages) - 1 else "¡Comenzar!",
                        on_click=lambda e: siguiente_onboarding(),
                        bgcolor=p["color"],
                        color="white"
                    )
                ], alignment=ft.MainAxisAlignment.SPACE_BETWEEN)
            ], horizontal_alignment=ft.CrossAxisAlignment.CENTER),
            padding=30,
            expand=True
        )
    
    def mostrar_onboarding():
        """Muestra la pantalla de onboarding"""
        onboarding_index[0] = 0
        contenedor_onboarding.content = crear_pagina_onboarding(0)
        contenedor_onboarding.visible = True
        contenedor_app.visible = False
        page.navigation_bar.visible = False
        page.floating_action_button.visible = False
        page.update()
    
    def siguiente_onboarding():
        """Avanza a la siguiente página del onboarding"""
        if onboarding_index[0] < len(onboarding_pages) - 1:
            onboarding_index[0] += 1
            contenedor_onboarding.content = crear_pagina_onboarding(onboarding_index[0])
            page.update()
        else:
            finalizar_onboarding()
    
    def finalizar_onboarding():
        """Finaliza el onboarding y muestra la app"""
        db.completar_onboarding()
        contenedor_onboarding.visible = False
        contenedor_app.visible = True
        page.navigation_bar.visible = True
        page.floating_action_button.visible = True
        actualizar_vista()
        page.update()
    
    # =====================================================
    # COMPONENTES PRINCIPALES DE LA APP
    # =====================================================
    
    # Texto del Balance
    txt_balance_total = ft.Text("$0", size=36, weight=ft.FontWeight.BOLD)
    txt_ingresos = ft.Text("$0", color="green", size=16, weight=ft.FontWeight.BOLD)
    txt_gastos = ft.Text("$0", color="red", size=16, weight=ft.FontWeight.BOLD)
    txt_suscripciones = ft.Text("$0", color="orange", size=16, weight=ft.FontWeight.BOLD)
    txt_prestamos = ft.Text("$0", color="purple", size=16, weight=ft.FontWeight.BOLD)
    txt_creditos = ft.Text("$0", color="indigo", size=16, weight=ft.FontWeight.BOLD)
    txt_ahorros = ft.Text("$0", color="teal", size=16, weight=ft.FontWeight.BOLD)
    txt_bancos = ft.Text("$0", color="cyan900", size=16, weight=ft.FontWeight.BOLD)
    txt_disponible = ft.Text("$0", size=20, weight=ft.FontWeight.BOLD, color="blue700")

    # Contenedores para diferentes vistas
    contenedor_principal = ft.Column(spacing=0, expand=True)

    # Campos para agregar nuevo movimiento
    input_desc = ft.TextField(
        label="Descripción",
        hint_text="Ej: Supermercado",
        color=colores["texto"],
        text_size=16,
        border_color=colores["input_border"],
        focused_border_color="blue900"
    )
    input_monto = ft.TextField(
        label="Monto",
        keyboard_type=ft.KeyboardType.NUMBER,
        color=colores["texto"],
        text_size=16,
        border_color=colores["input_border"],
        focused_border_color="blue900"
    )
    dropdown_tipo = ft.Dropdown(
        label="Tipo",
        options=[ft.dropdown.Option("gasto"), ft.dropdown.Option("ingreso")],
        value="gasto",
        on_change=lambda e: actualizar_opciones_destino()
    )
    dropdown_cat = ft.Dropdown(
        label="Categoría",
        options=[
            ft.dropdown.Option("Comida", "🍔 Comida"),
            ft.dropdown.Option("Transporte", "🚗 Transporte"),
            ft.dropdown.Option("Servicios", "💡 Servicios"),
            ft.dropdown.Option("Ocio", "🎮 Ocio"),
            ft.dropdown.Option("Salud", "💊 Salud"),
            ft.dropdown.Option("Salario", "💰 Salario"),
            ft.dropdown.Option("Compras", "🛒 Compras"),
            ft.dropdown.Option("Educación", "📚 Educación"),
            ft.dropdown.Option("Otro", "📌 Otro"),
        ],
        value="Comida"
    )

    categorias_base = ["Comida", "Transporte", "Servicios", "Ocio", "Salud", "Salario", "Compras", "Educación", "Otro"]

    def opciones_categoria(tipo_movimiento):
        permitidas = [categoria for categoria in categorias_base if tipo_movimiento == "ingreso" or categoria != "Salario"]
        personalizadas = [nombre for nombre, tipo_categoria in db.obtener_categorias_personalizadas(tipo_movimiento)]
        return [ft.dropdown.Option(categoria) for categoria in dict.fromkeys(permitidas + personalizadas)]
    dropdown_destino_movimiento = ft.Dropdown(
        label="Método de pago",
        options=[
            ft.dropdown.Option("efectivo", "💵 Efectivo"),
            ft.dropdown.Option("banco", "🏦 Cuenta bancaria"),
            ft.dropdown.Option("tarjeta_credito", "💳 Tarjeta de crédito"),
        ],
        value="efectivo",
        visible=True,
        on_change=lambda e: actualizar_selector_banco()
    )
    dropdown_banco_movimiento = ft.Dropdown(
        label="Selecciona el banco",
        options=[],
        visible=False
    )
    cuotas_movimiento = ft.TextField(
        label="Número de cuotas", value="1", keyboard_type=ft.KeyboardType.NUMBER, visible=False
    )
    
    def actualizar_opciones_destino():
        """Actualiza las etiquetas y opciones según el tipo de movimiento"""
        es_ingreso = dropdown_tipo.value == "ingreso"

        dropdown_cat.options = opciones_categoria(dropdown_tipo.value or "gasto")
        valores_categoria = {opcion.key for opcion in dropdown_cat.options}
        if dropdown_cat.value not in valores_categoria:
            dropdown_cat.value = "Salario" if es_ingreso else "Comida"

        dropdown_destino_movimiento.label = "Destino del ingreso" if es_ingreso else "Método de pago"
        opciones_destino = [
            ft.dropdown.Option("efectivo", "💵 Efectivo"),
            ft.dropdown.Option("banco", "🏦 Cuenta bancaria"),
        ]
        if not es_ingreso:
            opciones_destino.append(ft.dropdown.Option("tarjeta_credito", "💳 Tarjeta de crédito"))
        dropdown_destino_movimiento.options = opciones_destino
        valores_validos = {opcion.key for opcion in opciones_destino}
        if dropdown_destino_movimiento.value not in valores_validos:
            dropdown_destino_movimiento.value = "efectivo"

        actualizar_selector_banco()

    def actualizar_selector_banco():
        """Muestra solo cuentas compatibles con el método elegido."""
        medio_pago = dropdown_destino_movimiento.value
        cuotas_movimiento.visible = medio_pago == "tarjeta_credito"
        requiere_cuenta = medio_pago in ("banco", "tarjeta_credito")
        dropdown_banco_movimiento.visible = requiere_cuenta

        if medio_pago == "tarjeta_credito":
            dropdown_banco_movimiento.label = "Selecciona la tarjeta"
        else:
            dropdown_banco_movimiento.label = "Selecciona la cuenta bancaria"

        def es_tarjeta(cuenta):
            tipo = str(cuenta[2] or "").strip().casefold().replace("é", "e")
            return "credito" in tipo or "credit" in tipo

        cuentas = db.obtener_cuentas_bancarias() if requiere_cuenta else []
        opciones = [
            ft.dropdown.Option(f"cuenta_{cuenta[0]}", f"{cuenta[1]} ({cuenta[2]})")
            for cuenta in cuentas
            if es_tarjeta(cuenta) == (medio_pago == "tarjeta_credito")
        ]
        dropdown_banco_movimiento.options = opciones
        valores_validos = {opcion.key for opcion in opciones}
        if dropdown_banco_movimiento.value not in valores_validos:
            dropdown_banco_movimiento.value = opciones[0].key if opciones else None
        page.update()

    # --- Funciones de Lógica ---

    def actualizar_balance():
        """Actualiza los textos del balance"""
        ingresos, gastos, total = db.obtener_balance()
        total_suscripciones = db.obtener_total_suscripciones()
        total_cuotas_prestamos = db.obtener_total_cuotas_prestamos()
        total_cuotas_creditos = db.obtener_total_cuotas_creditos()
        cuotas_creditos_sin_gasto = db.obtener_cuotas_creditos_no_registradas_como_gasto()
        total_ahorros = db.obtener_total_ahorros()
        total_bancos = db.obtener_saldo_total_bancos()
        disponible = total - total_suscripciones - total_cuotas_prestamos - cuotas_creditos_sin_gasto
        
        txt_balance_total.value = f"${total:,.0f}"
        txt_ingresos.value = f"${ingresos:,.0f}"
        txt_gastos.value = f"${gastos:,.0f}"
        txt_suscripciones.value = f"${total_suscripciones:,.0f}"
        txt_prestamos.value = f"${total_cuotas_prestamos:,.0f}"
        txt_creditos.value = f"${total_cuotas_creditos:,.0f}"
        txt_ahorros.value = f"${total_ahorros:,.0f}"
        txt_bancos.value = f"${total_bancos:,.0f}"
        txt_disponible.value = f"${disponible:,.0f}"

    # =====================================================
    # DIÁLOGOS DE CONFIRMACIÓN Y EDICIÓN
    # =====================================================
    
    dialogo_confirmacion = ft.AlertDialog(
        modal=True,
        title=ft.Text("⚠️ Confirmar eliminación"),
        content=ft.Text("¿Estás seguro de que deseas eliminar este registro?"),
        actions=[
            ft.TextButton("Cancelar", on_click=lambda e: cerrar_dialogo()),
            ft.ElevatedButton("Eliminar", bgcolor="red", color="white", on_click=lambda e: None),
        ],
        actions_alignment=ft.MainAxisAlignment.END,
    )
    
    def cerrar_dialogo():
        dialogo_confirmacion.open = False
        page.update()
    
    def confirmar_borrado(tipo, id_registro, nombre=""):
        """Muestra diálogo de confirmación antes de borrar"""
        dialogo_confirmacion.content = ft.Text(f"¿Eliminar {nombre}?")
        dialogo_confirmacion.actions[1].on_click = lambda e: ejecutar_borrado(tipo, id_registro)
        dialogo_confirmacion.open = True
        page.update()

    respaldo_pendiente_importar = [None]
    aviso_restauracion = ft.Text(
        "Al confirmar, los registros actuales se reemplazarán por los del respaldo.",
        color=colores["texto_secundario"],
    )
    campo_respaldo_pegado = ft.TextField(
        label="Pega aquí el contenido JSON",
        multiline=True,
        min_lines=5,
        max_lines=9,
        visible=False,
        text_size=12,
    )

    def ejecutar_restauracion_respaldo(e):
        contenido = respaldo_pendiente_importar[0]
        if contenido is None:
            contenido = campo_respaldo_pegado.value
        if not contenido or not db.importar_datos(contenido):
            page.show_snack_bar(ft.SnackBar(
                content=ft.Text("No se pudo restaurar. El archivo no es un respaldo JSON válido."),
                bgcolor=colores["rojo"], duration=6000,
            ))
            return
        respaldo_pendiente_importar[0] = None
        campo_respaldo_pegado.value = ""
        campo_respaldo_pegado.visible = False
        dialogo_restauracion.open = False
        page.show_snack_bar(ft.SnackBar(
            content=ft.Text("✅ Respaldo restaurado correctamente."),
            bgcolor=colores["verde"], duration=5000,
        ))
        actualizar_vista()

    dialogo_restauracion = ft.AlertDialog(
        modal=True,
        title=ft.Text("Confirmar restauración"),
        content=ft.Column([aviso_restauracion, campo_respaldo_pegado], tight=True, scroll=ft.ScrollMode.AUTO),
        actions=[
            ft.TextButton("Cancelar", on_click=lambda e: (setattr(dialogo_restauracion, "open", False), page.update())),
            ft.ElevatedButton("Restaurar", bgcolor=colores["verde"], color="white", on_click=ejecutar_restauracion_respaldo),
        ],
        actions_alignment=ft.MainAxisAlignment.END,
    )

    def pedir_confirmacion_restauracion(contenido):
        respaldo_pendiente_importar[0] = contenido
        campo_respaldo_pegado.visible = False
        aviso_restauracion.value = "Al confirmar, los registros actuales se reemplazarán por los del respaldo."
        dialogo_restauracion.open = True
        page.update()

    def abrir_restauracion_pegada(e):
        respaldo_pendiente_importar[0] = None
        campo_respaldo_pegado.value = ""
        campo_respaldo_pegado.visible = True
        aviso_restauracion.value = "Pega el texto JSON copiado desde Exportar respaldo. Al confirmar se reemplazarán los datos actuales."
        dialogo_restauracion.open = True
        page.update()
    
    def ejecutar_borrado(tipo, id_registro):
        """Ejecuta el borrado después de confirmación"""
        if tipo == "movimiento":
            db.borrar_movimiento(id_registro)
        elif tipo == "suscripcion":
            db.borrar_suscripcion(id_registro)
        elif tipo == "prestamo":
            db.borrar_prestamo(id_registro)
        elif tipo == "ahorro":
            db.borrar_ahorro(id_registro)
        elif tipo == "credito":
            db.borrar_credito(id_registro)
        elif tipo == "cuenta":
            db.borrar_cuenta_bancaria(id_registro)
        elif tipo == "presupuesto":
            db.borrar_presupuesto(id_registro)
        
        cerrar_dialogo()
        actualizar_vista()
    
    # Variables para edición
    registro_editando = [None, None]  # [tipo, id]
    
    # =====================================================
    # BÚSQUEDA Y FILTROS
    # =====================================================
    
    input_busqueda = ft.TextField(
        label="🔍 Buscar",
        hint_text="Buscar movimientos...",
        border_radius=20,
        on_change=lambda e: aplicar_filtros()
    )
    
    filtro_categoria = ft.Dropdown(
        label="Categoría",
        options=[ft.dropdown.Option("", "Todas")] + [
            ft.dropdown.Option("Comida"), ft.dropdown.Option("Transporte"),
            ft.dropdown.Option("Servicios"), ft.dropdown.Option("Ocio"),
            ft.dropdown.Option("Salud"), ft.dropdown.Option("Salario"),
            ft.dropdown.Option("Compras"), ft.dropdown.Option("Educación"),
            ft.dropdown.Option("Otro"),
            *[ft.dropdown.Option(nombre) for nombre, _ in db.obtener_categorias_personalizadas()]
        ],
        value="",
        on_change=lambda e: aplicar_filtros()
    )
    
    filtro_tipo = ft.Dropdown(
        label="Tipo",
        options=[
            ft.dropdown.Option("", "Todos"),
            ft.dropdown.Option("ingreso", "Ingresos"),
            ft.dropdown.Option("gasto", "Gastos")
        ],
        value="",
        on_change=lambda e: aplicar_filtros()
    )
    
    mostrar_filtros = [False]
    
    def aplicar_filtros():
        """Aplica los filtros y actualiza la vista"""
        actualizar_vista()
    
    def toggle_filtros():
        """Muestra/oculta los filtros"""
        mostrar_filtros[0] = not mostrar_filtros[0]
        actualizar_vista()
    
    # =====================================================
    # VISTA DE INICIO CON MEJORAS
    # =====================================================
    
    def crear_vista_inicio():
        """Crea la vista principal con gráficos interactivos y movimientos"""
        colores = get_colores()
        
        # Datos del mes actual
        ahora = datetime.datetime.now()
        mes_actual = ahora.month
        anio_actual = ahora.year
        meses_nombres = ["Enero", "Febrero", "Marzo", "Abril", "Mayo", "Junio", 
                        "Julio", "Agosto", "Septiembre", "Octubre", "Noviembre", "Diciembre"]
        mes_nombre = meses_nombres[mes_actual - 1]
        
        # Obtener datos financieros del mes
        ingresos_mes, gastos_mes = db.obtener_balance_mensual(mes_actual, anio_actual)
        total_subs = db.obtener_total_suscripciones()
        total_cuotas = db.obtener_total_cuotas_prestamos()
        total_creditos = db.obtener_cuotas_creditos_para_mes(mes_actual, anio_actual)
        gastos_fijos = total_subs + total_cuotas + total_creditos
        disponible_mes = ingresos_mes - gastos_mes - gastos_fijos
        disponible_mes -= db.obtener_reserva_ahorro_mes(mes_actual, anio_actual)
        disponible_mes -= db.obtener_prestado_personal_mes(mes_actual, anio_actual)
        
        # Gastos por categoría
        gastos_categoria = db.obtener_gastos_por_categoria(mes_actual, anio_actual)
        
        # Colores para categorías
        colores_cat = {
            "Comida": "#FF6384", "Transporte": "#36A2EB", "Servicios": "#FFCE56",
            "Ocio": "#4BC0C0", "Salud": "#9966FF", "Salario": "#2ECC71",
            "Compras": "#FF9F40", "Educación": "#E74C3C", "Otro": "#95A5A6"
        }
        
        # === GRÁFICO CIRCULAR DE DISTRIBUCIÓN ===
        def crear_grafico_circular():
            total_egresos = gastos_mes + gastos_fijos
            if total_egresos <= 0:
                return ft.Container(
                    content=ft.Text("Sin gastos este mes", color=colores["texto_secundario"], italic=True),
                    alignment=ft.alignment.center,
                    padding=20
                )
            
            # Calcular porcentajes para el anillo
            pct_gastos = (gastos_mes / total_egresos * 100) if total_egresos > 0 else 0
            pct_fijos = (gastos_fijos / total_egresos * 100) if total_egresos > 0 else 0
            
            return ft.Container(
                content=ft.Column([
                    ft.Row([
                        ft.Stack([
                            ft.Container(
                                width=100, height=100,
                                border_radius=50,
                                bgcolor=colores["borde"],
                            ),
                            ft.Container(
                                width=100, height=100,
                                content=ft.Column([
                                    ft.Text(f"${total_egresos:,.0f}", size=14, weight=ft.FontWeight.BOLD, color=colores["texto"]),
                                    ft.Text("Total", size=10, color=colores["texto_secundario"])
                                ], alignment=ft.MainAxisAlignment.CENTER, horizontal_alignment=ft.CrossAxisAlignment.CENTER),
                            ),
                        ]),
                        ft.Column([
                            ft.Row([
                                ft.Container(width=12, height=12, bgcolor=colores["rojo"], border_radius=3),
                                ft.Text(f"Gastos: {pct_gastos:.0f}%", size=12, color=colores["texto"])
                            ], spacing=8),
                            ft.Row([
                                ft.Container(width=12, height=12, bgcolor=colores["naranja"], border_radius=3),
                                ft.Text(f"Fijos: {pct_fijos:.0f}%", size=12, color=colores["texto"])
                            ], spacing=8),
                        ], spacing=8)
                    ], alignment=ft.MainAxisAlignment.SPACE_AROUND),
                ]),
                padding=10
            )
        
        # === BARRA DE PROGRESO DEL MES ===
        def crear_barra_progreso_mes():
            dia_actual = ahora.day
            dias_mes = 31 if mes_actual in [1,3,5,7,8,10,12] else 30 if mes_actual in [4,6,9,11] else 29 if anio_actual % 4 == 0 else 28
            progreso_dias = dia_actual / dias_mes
            
            # Calcular si vamos bien o mal
            if ingresos_mes > 0:
                progreso_gastos = (gastos_mes + gastos_fijos) / ingresos_mes
                estado_color = colores["verde"] if progreso_gastos <= progreso_dias else colores["rojo"]
                estado_texto = "✅ Vas bien" if progreso_gastos <= progreso_dias else "⚠️ Cuidado"
            else:
                progreso_gastos = 0
                estado_color = colores["texto_secundario"]
                estado_texto = "Sin ingresos"
            
            return ft.Container(
                content=ft.Column([
                    ft.Row([
                        ft.Text(f"📅 Día {dia_actual} de {dias_mes}", size=13, color=colores["texto"]),
                        ft.Text(estado_texto, size=13, color=estado_color, weight=ft.FontWeight.BOLD)
                    ], alignment=ft.MainAxisAlignment.SPACE_BETWEEN),
                    ft.ProgressBar(value=progreso_dias, color=colores["azul"], bgcolor=colores["borde"], height=8),
                    ft.Row([
                        ft.Text(f"Gastado: ${gastos_mes + gastos_fijos:,.0f}", size=11, color=colores["rojo"]),
                        ft.Text(f"de ${ingresos_mes:,.0f}", size=11, color=colores["texto_secundario"])
                    ], alignment=ft.MainAxisAlignment.SPACE_BETWEEN),
                ], spacing=8),
                padding=15,
                bgcolor=colores["tarjeta"],
                border_radius=12,
                margin=ft.margin.only(left=10, right=10, bottom=10)
            )
        
        # === MINI GRÁFICO DE CATEGORÍAS ===
        def crear_grafico_categorias_mini():
            if not gastos_categoria:
                return ft.Container()
            
            total_gastos = sum([g[1] for g in gastos_categoria])
            max_gasto = max([g[1] for g in gastos_categoria]) if gastos_categoria else 1
            
            # Solo mostrar top 4 categorías
            top_cats = sorted(gastos_categoria, key=lambda x: x[1], reverse=True)[:4]
            
            barras = []
            for cat, monto in top_cats:
                pct = (monto / total_gastos * 100) if total_gastos > 0 else 0
                ancho = (monto / max_gasto) if max_gasto > 0 else 0
                color = colores_cat.get(cat, "#95A5A6")
                
                barras.append(
                    ft.Row([
                        ft.Container(
                            content=ft.Text(cat[:8], size=10, color=colores["texto"]),
                            width=65
                        ),
                        ft.Container(
                            content=ft.Container(
                                width=ancho * 120,
                                height=16,
                                bgcolor=color,
                                border_radius=4,
                            ),
                            bgcolor=colores["borde"],
                            border_radius=4,
                            width=120,
                            height=16,
                        ),
                        ft.Text(f"{pct:.0f}%", size=10, color=colores["texto_secundario"], width=35)
                    ], spacing=5)
                )
            
            return ft.Container(
                content=ft.Column([
                    ft.Text("🏷️ Top Gastos", size=13, weight=ft.FontWeight.BOLD, color=colores["texto"]),
                    ft.Divider(height=5, color="transparent"),
                    *barras
                ], spacing=6),
                padding=15,
                bgcolor=colores["tarjeta"],
                border_radius=12,
                margin=ft.margin.only(left=10, right=10, bottom=10)
            )
        
        # === RESUMEN RÁPIDO ===
        def crear_resumen_rapido():
            return ft.Container(
                content=ft.Column([
                    ft.Row([
                        ft.Text(f"💰 {mes_nombre} {anio_actual}", size=18, weight=ft.FontWeight.BOLD, color=colores["texto"]),
                    ]),
                    ft.Divider(height=10, color="transparent"),
                    ft.Row([
                        ft.Container(
                            content=ft.Column([
                                ft.Icon("trending_up", color=colores["verde"], size=22),
                                ft.Text(f"${ingresos_mes:,.0f}", size=11, weight=ft.FontWeight.BOLD, color=colores["verde"], max_lines=1, overflow=ft.TextOverflow.ELLIPSIS),
                                ft.Text("Ingresos", size=10, color=colores["texto_secundario"])
                            ], horizontal_alignment=ft.CrossAxisAlignment.CENTER, spacing=2),
                            bgcolor=colores["verde_bg"],
                            padding=10,
                            border_radius=10,
                            expand=True
                        ),
                        ft.Container(
                            content=ft.Column([
                                ft.Icon("trending_down", color=colores["rojo"], size=22),
                                ft.Text(f"${gastos_mes:,.0f}", size=11, weight=ft.FontWeight.BOLD, color=colores["rojo"], max_lines=1, overflow=ft.TextOverflow.ELLIPSIS),
                                ft.Text("Gastos", size=10, color=colores["texto_secundario"])
                            ], horizontal_alignment=ft.CrossAxisAlignment.CENTER, spacing=2),
                            bgcolor=colores["rojo_bg"],
                            padding=10,
                            border_radius=10,
                            expand=True
                        ),
                        ft.Container(
                            content=ft.Column([
                                ft.Icon("account_balance_wallet", color=colores["azul"], size=22),
                                ft.Text(f"${disponible_mes:,.0f}", size=11, weight=ft.FontWeight.BOLD,
                                       color=colores["verde"] if disponible_mes >= 0 else colores["rojo"],
                                       max_lines=1, overflow=ft.TextOverflow.ELLIPSIS),
                                ft.Text("Disponible", size=10, color=colores["texto_secundario"])
                            ], horizontal_alignment=ft.CrossAxisAlignment.CENTER, spacing=2),
                            bgcolor=colores["azul_bg"],
                            padding=10,
                            border_radius=10,
                            expand=True
                        ),
                    ], spacing=8),
                ]),
                padding=15,
                margin=10,
                bgcolor=colores["tarjeta"],
                border_radius=15,
                shadow=ft.BoxShadow(spread_radius=0, blur_radius=8, color="black12", offset=ft.Offset(0, 2))
            )
        
        # === LISTA DE MOVIMIENTOS ===
        lista_movimientos = ft.ListView(spacing=8, padding=10, expand=True)
        
        texto_busqueda = input_busqueda.value if input_busqueda.value else ""
        cat_filtro = filtro_categoria.value if filtro_categoria.value else None
        tipo_filtro = filtro_tipo.value if filtro_tipo.value else None
        
        if texto_busqueda or cat_filtro or tipo_filtro:
            movimientos = db.buscar_movimientos(texto_busqueda, cat_filtro, tipo_filtro)
        else:
            movimientos = db.obtener_movimientos()[:10]  # Solo últimos 10
        
        if not movimientos:
            lista_movimientos.controls.append(
                ft.Container(
                    content=ft.Text("No hay movimientos aún.\n¡Agrega tu primer movimiento!", 
                                   italic=True, text_align=ft.TextAlign.CENTER, size=14, color=colores["texto_secundario"]),
                    padding=30
                )
            )
        else:
            for mov in movimientos:
                if len(mov) >= 7:
                    id_mov, tipo, cat, monto, desc, fecha, modo = mov[:7]
                    nombre_cuenta = mov[7] if len(mov) > 7 else None
                else:
                    id_mov, tipo, cat, monto, desc, fecha = mov
                    modo = None
                    nombre_cuenta = None

                etiquetas_pago = {
                    "efectivo": "Efectivo",
                    "banco": "Banco",
                    "tarjeta_credito": "Tarjeta",
                }
                detalle = f"{cat} · {fecha}"
                if modo in etiquetas_pago:
                    detalle += f" · {etiquetas_pago[modo]}"
                    if nombre_cuenta:
                        detalle += f": {nombre_cuenta}"
                
                icono = "trending_down" if tipo == "gasto" else "trending_up"
                color_icono = colores["rojo"] if tipo == "gasto" else colores["verde"]
                
                item = ft.Container(
                    content=ft.Row([
                        ft.Icon(icono, color=color_icono, size=24),
                        ft.Column([
                            ft.Text(desc, weight=ft.FontWeight.W_500, size=14, color=colores["texto"]),
                            ft.Text(detalle, size=11, color=colores["texto_secundario"]),
                        ], expand=True, spacing=1),
                        ft.Column([
                            ft.Text(f"${monto:,.0f}", weight=ft.FontWeight.BOLD, color=color_icono, size=14),
                            ft.Row([
                                ft.IconButton(
                                    icon="edit_outlined",
                                    icon_color=colores["azul"],
                                    icon_size=16,
                                    tooltip="Editar",
                                    on_click=lambda e, m=mov: abrir_editar_movimiento(m)
                                ),
                                ft.IconButton(
                                    icon="delete_outline", 
                                    icon_color=colores["rojo"],
                                    icon_size=16,
                                    tooltip="Borrar",
                                    on_click=lambda e, x=id_mov, d=desc: confirmar_borrado("movimiento", x, d)
                                )
                            ], spacing=0)
                        ], alignment=ft.MainAxisAlignment.END, horizontal_alignment=ft.CrossAxisAlignment.END)
                    ], alignment=ft.MainAxisAlignment.SPACE_BETWEEN),
                    padding=10,
                    border_radius=10,
                    bgcolor=colores["tarjeta"],
                    border=ft.border.all(1, colores["borde"]),
                )
                lista_movimientos.controls.append(item)
        
        # Barra de búsqueda compacta
        barra_busqueda = ft.Container(
            content=ft.Row([
                ft.Container(content=input_busqueda, expand=True),
                ft.IconButton(
                    icon="filter_list",
                    icon_color=colores["azul"],
                    tooltip="Filtros",
                    on_click=lambda e: toggle_filtros()
                )
            ]),
            padding=ft.padding.only(left=10, right=10),
        )
        
        return ft.Column([
            crear_resumen_rapido(),
            crear_barra_progreso_mes(),
            crear_grafico_categorias_mini(),
            ft.Container(
                content=ft.Row([
                    ft.Text("📋 Últimos Movimientos", size=14, weight=ft.FontWeight.BOLD, color=colores["texto"]),
                    ft.Text(f"({len(movimientos)})", size=12, color=colores["texto_secundario"])
                ]),
                padding=ft.padding.only(left=15, top=5, bottom=5)
            ),
            barra_busqueda,
            lista_movimientos
        ], spacing=0, expand=True, scroll=ft.ScrollMode.AUTO)
    
    def crear_vista_suscripciones():
        """Crea la vista de suscripciones"""
        colores = get_colores()
        lista_subs = ft.ListView(spacing=10, padding=10, expand=True)
        
        suscripciones = db.obtener_suscripciones()
        total = db.obtener_total_suscripciones()
        
        # Header con total
        header = ft.Container(
            content=ft.Column([
                ft.Text("📆 Suscripciones Activas", size=20, weight=ft.FontWeight.BOLD, color=colores["texto"]),
                ft.Divider(height=10, color="transparent"),
                ft.Row([
                    ft.Text("Total mensual:", size=16, color=colores["texto_secundario"]),
                    ft.Text(f"${total:,.0f}", size=24, weight=ft.FontWeight.BOLD, color=colores["naranja"])
                ], alignment=ft.MainAxisAlignment.SPACE_BETWEEN)
            ]),
            padding=20,
            bgcolor=colores["naranja_bg"],
            border_radius=15,
            margin=10,
            border=ft.border.all(1, colores["borde"])
        )
        
        if not suscripciones:
            lista_subs.controls.append(
                ft.Container(
                    content=ft.Text("No tienes suscripciones activas.\n¡Agrega tus servicios recurrentes!", 
                                   italic=True, text_align=ft.TextAlign.CENTER, size=14, color=colores["texto_secundario"]),
                    padding=40
                )
            )
        else:
            for sub in suscripciones:
                id_sub, nombre, monto, dia_cobro, activa = sub
                
                item = ft.Container(
                    content=ft.Row([
                        ft.Icon("subscriptions", color=colores["naranja"], size=28),
                        ft.Column([
                            ft.Text(nombre, weight=ft.FontWeight.BOLD, size=15, color=colores["texto"]),
                            ft.Text(f"Se cobra el día {dia_cobro} de cada mes", size=12, color=colores["texto_secundario"]),
                        ], expand=True, spacing=2),
                        ft.Column([
                            ft.Text(f"${monto:,.0f}/mes", weight=ft.FontWeight.BOLD, color=colores["naranja"], size=16),
                            ft.Row([
                                ft.IconButton(
                                    icon="edit_outlined",
                                    icon_color=colores["azul"],
                                    icon_size=18,
                                    tooltip="Editar",
                                    on_click=lambda e, s=sub: abrir_editar_suscripcion(s)
                                ),
                                ft.IconButton(
                                    icon="delete_outline", 
                                    icon_color=colores["rojo"],
                                    icon_size=18,
                                    tooltip="Eliminar",
                                    on_click=lambda e, x=id_sub, n=nombre: confirmar_borrado("suscripcion", x, n)
                                )
                            ], spacing=0)
                        ], alignment=ft.MainAxisAlignment.END, horizontal_alignment=ft.CrossAxisAlignment.END)
                    ], alignment=ft.MainAxisAlignment.SPACE_BETWEEN),
                    padding=12,
                    border_radius=12,
                    bgcolor=colores["tarjeta"],
                    border=ft.border.all(1, colores["borde"]),
                )
                lista_subs.controls.append(item)
        
        return ft.Column([header, lista_subs], spacing=0, expand=True)
    
    def abrir_formulario_por_cobrar(deuda_id=None):
        persona = ft.TextField(label="Persona")
        concepto = ft.TextField(label="Concepto (opcional)")
        monto = ft.TextField(label="Monto", keyboard_type=ft.KeyboardType.NUMBER, on_change=formatear_campo_importe)
        vencimiento = ft.TextField(label="Vencimiento AAAA-MM-DD (opcional)")
        destino = ft.Dropdown(label="Sacar de" if deuda_id is None else "Recibir en", hint_text="Elige efectivo o banco", options=[
            ft.dropdown.Option("efectivo", "Efectivo"),
            *[ft.dropdown.Option(f"banco_{c[0]}", f"{c[1]} ({c[2]})")
              for c in db.obtener_cuentas_bancarias()
              if "credit" not in str(c[2]).lower().replace("é", "e")],
        ])

        def cerrar(_):
            dialogo.open = False
            page.update()

        def guardar(_):
            try:
                valor = float(normalizar_texto_importe(monto.value))
                if valor <= 0:
                    raise ValueError()
                fecha = (vencimiento.value or "").strip()
                if fecha:
                    datetime.date.fromisoformat(fecha)
                if deuda_id is None:
                    if not (persona.value or "").strip():
                        persona.error_text = "Ingresa el nombre."
                        page.update()
                        return
                    if not destino.value:
                        destino.error_text = "Selecciona efectivo o una cuenta."
                        page.update()
                        return
                    cuenta_id = int(destino.value.split("_", 1)[1]) if destino.value.startswith("banco_") else None
                    ok = db.agregar_por_cobrar(persona.value, concepto.value, valor, fecha or None, cuenta_id)
                else:
                    if not destino.value:
                        destino.error_text = "Selecciona efectivo o una cuenta."
                        page.update()
                        return
                    cuenta_id = int(destino.value.split("_", 1)[1]) if destino.value.startswith("banco_") else None
                    ok = db.registrar_cobro_personal(deuda_id, valor, cuenta_id)
                if not ok:
                    monto.error_text = "No se pudo guardar. Revisa el saldo pendiente."
                    page.update()
                    return
            except (ValueError, TypeError):
                monto.error_text = "Revisa el monto y la fecha."
                page.update()
                return
            dialogo.open = False
            page.update()
            actualizar_vista()
            page.show_snack_bar(ft.SnackBar(content=ft.Text("Registro guardado"), bgcolor=get_colores()["verde"]))

        dialogo = ft.AlertDialog(
            modal=True, title=ft.Text("Registrar deuda a mi favor" if deuda_id is None else "Registrar cobro"),
            content=ft.Column(
                [persona, concepto, monto, destino, vencimiento] if deuda_id is None else [monto, destino],
                tight=True, scroll=ft.ScrollMode.AUTO,
            ),
            actions=[ft.TextButton("Cancelar", on_click=cerrar), ft.ElevatedButton("Guardar", on_click=guardar)],
        )
        page.open(dialogo)

    def eliminar_por_cobrar_saldado(id_deuda, persona):
        def cancelar(_):
            dialogo.open = False
            page.update()

        def confirmar(_):
            ok = db.archivar_por_cobrar_saldado(id_deuda)
            dialogo.open = False
            page.update()
            actualizar_vista()
            page.show_snack_bar(ft.SnackBar(
                content=ft.Text("Deuda retirada de la lista" if ok else "La deuda aún tiene saldo pendiente."),
                bgcolor=get_colores()["verde"] if ok else "red",
            ))

        dialogo = ft.AlertDialog(
            modal=True, title=ft.Text("Eliminar de la lista"),
            content=ft.Text(f"¿Retirar la deuda saldada de {persona}? Sus cobros se conservarán en el balance."),
            actions=[ft.TextButton("Cancelar", on_click=cancelar),
                     ft.ElevatedButton("Eliminar", on_click=confirmar, bgcolor="red", color="white")],
        )
        page.open(dialogo)

    def crear_vista_por_cobrar():
        colores = get_colores()
        deudas = db.obtener_por_cobrar()
        total = sum(monto - cobrado for _, _, _, monto, _, _, cobrado in deudas)
        tarjetas = ft.ListView(expand=True, spacing=10, padding=10)
        for id_deuda, persona, concepto, monto, fecha, vencimiento, cobrado in deudas:
            pendiente = monto - cobrado
            tarjetas.controls.append(ft.Container(
                content=ft.Column([
                    ft.Text(persona, size=17, weight=ft.FontWeight.BOLD, color=colores["texto"]),
                    ft.Text(concepto or "Préstamo personal", color=colores["texto_secundario"]),
                    ft.Text(f"Pendiente: ${pendiente:,.0f}", color=colores["verde"]),
                    ft.Text(f"Cobrado: ${cobrado:,.0f} · Total: ${monto:,.0f}", color=colores["texto"]),
                    ft.Text(f"Vence: {vencimiento or 'Sin fecha'}", color=colores["texto_secundario"]),
                    ft.ElevatedButton("Registrar cobro", visible=pendiente > 0,
                                      on_click=lambda e, x=id_deuda: abrir_formulario_por_cobrar(x)),
                    ft.OutlinedButton("Eliminar saldado", icon="delete_outline", visible=pendiente <= 0,
                                      on_click=lambda e, x=id_deuda, p=persona: eliminar_por_cobrar_saldado(x, p)),
                ], spacing=6), padding=14, bgcolor=colores["tarjeta"], border_radius=12,
            ))
        if not deudas:
            tarjetas.controls.append(ft.Text("No hay deudas a tu favor registradas.", color=colores["texto_secundario"]))
        return ft.Column([
            ft.Container(content=ft.Column([
                ft.Text("Por cobrar", size=20, weight=ft.FontWeight.BOLD, color=colores["texto"]),
                ft.Text(f"Pendiente total: ${total:,.0f}", color=colores["verde"], size=16),
                ft.ElevatedButton("Agregar deuda", icon="add", on_click=lambda e: abrir_formulario_por_cobrar()),
            ]), padding=16),
            tarjetas,
        ], expand=True)

    def crear_vista_prestamos():
        """Crea la vista de préstamos bancarios"""
        colores = get_colores()
        lista_prestamos = ft.ListView(spacing=10, padding=10, expand=True)
        
        prestamos = db.obtener_prestamos()
        total_cuotas = db.obtener_total_cuotas_prestamos()
        deuda_total = db.obtener_deuda_total()
        
        # Header con totales
        header = ft.Container(
            content=ft.Column([
                ft.Text("🏦 Préstamos Bancarios", size=20, weight=ft.FontWeight.BOLD, color=colores["texto"]),
                ft.Divider(height=10, color="transparent"),
                ft.Row([
                    ft.Container(
                        content=ft.Column([
                            ft.Text("Cuotas/mes", size=12, color=colores["texto_secundario"]),
                            ft.Text(f"${total_cuotas:,.0f}", size=20, weight=ft.FontWeight.BOLD, color=colores["purple"])
                        ], horizontal_alignment=ft.CrossAxisAlignment.CENTER),
                        expand=True
                    ),
                    ft.Container(
                        content=ft.Column([
                            ft.Text("Deuda total", size=12, color=colores["texto_secundario"]),
                            ft.Text(f"${deuda_total:,.0f}", size=20, weight=ft.FontWeight.BOLD, color=colores["rojo"])
                        ], horizontal_alignment=ft.CrossAxisAlignment.CENTER),
                        expand=True
                    ),
                ], alignment=ft.MainAxisAlignment.SPACE_AROUND)
            ]),
            padding=20,
            bgcolor=colores["purple_bg"],
            border_radius=15,
            margin=10,
            border=ft.border.all(1, colores["borde"])
        )
        
        if not prestamos:
            lista_prestamos.controls.append(
                ft.Container(
                    content=ft.Text("No tienes préstamos registrados.\n¡Mantén control de tus deudas bancarias!", 
                                   italic=True, text_align=ft.TextAlign.CENTER, size=14, color=colores["texto_secundario"]),
                    padding=40
                )
            )
        else:
            for prestamo in prestamos:
                id_pres, banco, monto_total, monto_pagado, cuota_mensual, dia_pago, fecha_inicio, activo = prestamo
                
                saldo_pendiente = monto_total - monto_pagado
                porcentaje_pagado = (monto_pagado / monto_total * 100) if monto_total > 0 else 0
                
                item = ft.Container(
                    content=ft.Column([
                        ft.Row([
                            ft.Icon("account_balance", color=colores["purple"], size=28),
                            ft.Column([
                                ft.Text(banco, weight=ft.FontWeight.BOLD, size=15, color=colores["texto"]),
                                ft.Text(f"Cuota: ${cuota_mensual:,.0f}/mes · Día {dia_pago}", size=12, color=colores["texto_secundario"]),
                            ], expand=True, spacing=2),
                            ft.IconButton(
                                icon="delete_outline", 
                                icon_color=colores["rojo"],
                                icon_size=20,
                                tooltip="Eliminar",
                                on_click=lambda e, x=id_pres, b=banco: confirmar_borrado("prestamo", x, b)
                            )
                        ], alignment=ft.MainAxisAlignment.SPACE_BETWEEN),
                        ft.Divider(height=5, color="transparent"),
                        ft.Row([
                            ft.Column([
                                ft.Text("Pagado", size=11, color=colores["texto_secundario"]),
                                ft.Text(f"${monto_pagado:,.0f}", size=14, weight=ft.FontWeight.BOLD, color=colores["verde"]),
                            ]),
                            ft.Column([
                                ft.Text("Pendiente", size=11, color=colores["texto_secundario"]),
                                ft.Text(f"${saldo_pendiente:,.0f}", size=14, weight=ft.FontWeight.BOLD, color=colores["rojo"]),
                            ]),
                            ft.Column([
                                ft.Text("Total", size=11, color=colores["texto_secundario"]),
                                ft.Text(f"${monto_total:,.0f}", size=14, weight=ft.FontWeight.BOLD, color=colores["texto"]),
                            ]),
                        ], alignment=ft.MainAxisAlignment.SPACE_AROUND),
                        ft.ProgressBar(value=porcentaje_pagado/100, color=colores["purple"], bgcolor=colores["borde"]),
                        ft.Text(f"{porcentaje_pagado:.1f}% pagado", size=11, color=colores["purple"], text_align=ft.TextAlign.CENTER),
                        ft.Row([
                            ft.ElevatedButton(
                                "Pagar", icon="payment", expand=True,
                                disabled=saldo_pendiente <= 0,
                                on_click=lambda e, x=id_pres, cuota=cuota_mensual, saldo=saldo_pendiente:
                                    pagar_cuota_prestamo(x, min(cuota, saldo)),
                                bgcolor=colores["purple"], color="white",
                            ),
                            ft.OutlinedButton(
                                "Abonar", icon="add", expand=True,
                                disabled=saldo_pendiente <= 0,
                                on_click=lambda e, x=id_pres, saldo=saldo_pendiente: abrir_registrar_pago(x, saldo),
                            ),
                        ]),
                    ], spacing=8),
                    padding=12,
                    border_radius=12,
                    bgcolor=colores["tarjeta"],
                    border=ft.border.all(1, colores["borde"]),
                )
                lista_prestamos.controls.append(item)
        
        return ft.Column([header, lista_prestamos], spacing=0, expand=True)
    
    def crear_vista_creditos():
        """Crea la vista de compras a crédito"""
        colores = get_colores()
        lista_creditos = ft.ListView(spacing=10, padding=10, expand=True)
        
        creditos = db.obtener_creditos()
        total_cuotas = db.obtener_total_cuotas_creditos()
        deuda_total = db.obtener_deuda_total_creditos()
        
        # Header con totales
        header = ft.Container(
            content=ft.Column([
                ft.Text("💳 Compras a Crédito", size=20, weight=ft.FontWeight.BOLD, color=colores["texto"]),
                ft.Divider(height=10, color="transparent"),
                ft.Row([
                    ft.Container(
                        content=ft.Column([
                            ft.Text("Cuotas/mes", size=12, color=colores["texto_secundario"]),
                            ft.Text(f"${total_cuotas:,.0f}", size=20, weight=ft.FontWeight.BOLD, color=colores["indigo"])
                        ], horizontal_alignment=ft.CrossAxisAlignment.CENTER),
                        expand=True
                    ),
                    ft.Container(
                        content=ft.Column([
                            ft.Text("Deuda total", size=12, color=colores["texto_secundario"]),
                            ft.Text(f"${deuda_total:,.0f}", size=20, weight=ft.FontWeight.BOLD, color=colores["rojo"])
                        ], horizontal_alignment=ft.CrossAxisAlignment.CENTER),
                        expand=True
                    ),
                ], alignment=ft.MainAxisAlignment.SPACE_AROUND)
            ]),
            padding=20,
            bgcolor=colores["indigo_bg"],
            border_radius=15,
            margin=10
        )
        
        if not creditos:
            lista_creditos.controls.append(
                ft.Container(
                    content=ft.Text("No tienes compras a crédito.\n¡Controla tus compras en meses sin intereses!", 
                                   italic=True, text_align=ft.TextAlign.CENTER, size=14, color=colores["texto_secundario"]),
                    padding=40
                )
            )
        else:
            for credito in creditos:
                # credito = (id, descripcion, banco, monto_total, meses_sin_intereses, cuota_mensual, meses_pagados, fecha_compra, tasa_interes, pagado)
                id_cred, descripcion, banco, monto_total, meses_totales, cuota_mensual, meses_pagados, fecha_compra, tasa_interes, pagado = credito
                
                meses_restantes = meses_totales - meses_pagados
                saldo_pendiente = max(0, max(monto_total, meses_totales * cuota_mensual) -
                                      max(db.detalle_saldo_credito(id_cred)[3], meses_pagados * cuota_mensual))
                porcentaje_pagado = (meses_pagados / meses_totales * 100) if meses_totales > 0 else 0
                
                # Determinar si tiene intereses
                tipo_credito = "Sin intereses" if tasa_interes == 0 else f"Interés: {tasa_interes:.1f}% mensual"
                
                item = ft.Container(
                    content=ft.Column([
                        ft.Row([
                            ft.Icon("credit_card", color=colores["indigo"], size=28),
                            ft.Column([
                                ft.Text(descripcion, weight=ft.FontWeight.BOLD, size=15, color=colores["texto"]),
                                ft.Text(f"{banco} · {fecha_compra}", size=12, color=colores["texto_secundario"]),
                                ft.Text(tipo_credito, size=11, color=colores["indigo"], italic=True),
                            ], expand=True, spacing=2),
                            ft.IconButton(
                                icon="delete_outline", 
                                icon_color=colores["texto_secundario"],
                                icon_size=20,
                                tooltip="Eliminar",
                                on_click=lambda e, x=id_cred: borrar_credito(x)
                            )
                        ], alignment=ft.MainAxisAlignment.SPACE_BETWEEN),
                        ft.Divider(height=5, color="transparent"),
                        ft.Row([
                            ft.Column([
                                ft.Text("Cuota mensual", size=11, color=colores["texto_secundario"]),
                                ft.Text(f"${cuota_mensual:,.0f}", size=14, weight=ft.FontWeight.BOLD, color=colores["indigo"]),
                            ]),
                            ft.Column([
                                ft.Text("Meses", size=11, color=colores["texto_secundario"]),
                                ft.Text(f"{meses_pagados}/{meses_totales}", size=14, weight=ft.FontWeight.BOLD, color=colores["texto"]),
                            ]),
                            ft.Column([
                                ft.Text("Pendiente", size=11, color=colores["texto_secundario"]),
                                ft.Text(f"${saldo_pendiente:,.0f}", size=14, weight=ft.FontWeight.BOLD, color=colores["rojo"]),
                            ]),
                        ], alignment=ft.MainAxisAlignment.SPACE_AROUND),
                        ft.ProgressBar(value=porcentaje_pagado/100, color=colores["indigo"], bgcolor=colores["indigo_bg"]),
                        ft.Text(f"{porcentaje_pagado:.1f}% pagado · Faltan {meses_restantes} meses", size=11, color=colores["indigo"], text_align=ft.TextAlign.CENTER),
                        ft.Row([
                            ft.ElevatedButton("Pagar cuota", icon="payment", expand=True,
                                on_click=lambda e, x=id_cred: registrar_pago_credito_directo(x),
                                bgcolor=colores["indigo"], color="white"),
                            ft.OutlinedButton("Abonar", icon="add", expand=True,
                                on_click=lambda e, x=id_cred: registrar_pago_credito_directo(x, abono=True)),
                        ])
                    ], spacing=8),
                    padding=12,
                    border_radius=12,
                    bgcolor=colores["tarjeta"],
                    border=ft.border.all(1, colores["borde"]),
                    shadow=ft.BoxShadow(spread_radius=0, blur_radius=4, color="black12", offset=ft.Offset(0, 2))
                )
                lista_creditos.controls.append(item)
        
        return ft.Column([header, lista_creditos], spacing=0, expand=True)
    
    def crear_vista_ahorros():
        """Crea la vista de ahorros"""
        colores = get_colores()
        lista_ahorros = ft.ListView(spacing=10, padding=10, expand=True)
        
        ahorros = db.obtener_ahorros()
        total_ahorrado = db.obtener_total_ahorros()
        
        # Header con total
        header = ft.Container(
            content=ft.Column([
                ft.Text("🎯 Mis Ahorros", size=20, weight=ft.FontWeight.BOLD, color=colores["texto"]),
                ft.Divider(height=10, color="transparent"),
                ft.Row([
                    ft.Text("Total ahorrado:", size=16, color=colores["texto_secundario"]),
                    ft.Text(f"${total_ahorrado:,.0f}", size=24, weight=ft.FontWeight.BOLD, color=colores["teal"])
                ], alignment=ft.MainAxisAlignment.SPACE_BETWEEN)
            ]),
            padding=20,
            bgcolor=colores["teal_bg"],
            border_radius=15,
            margin=10
        )
        
        if not ahorros:
            lista_ahorros.controls.append(
                ft.Container(
                    content=ft.Text("No tienes metas de ahorro activas.\n¡Empieza a ahorrar para tus objetivos!", 
                                   italic=True, text_align=ft.TextAlign.CENTER, size=14, color=colores["texto_secundario"]),
                    padding=40
                )
            )
        else:
            for ahorro in ahorros:
                # ahorro = (id, nombre, meta, monto_actual, fecha_inicio, completado)
                id_aho, nombre, meta, monto_actual, fecha_inicio, completado = ahorro
                
                falta = meta - monto_actual
                porcentaje = (monto_actual / meta * 100) if meta > 0 else 0
                
                item = ft.Container(
                    content=ft.Column([
                        ft.Row([
                            ft.Icon("savings", color=colores["teal"], size=28),
                            ft.Column([
                                ft.Text(nombre, weight=ft.FontWeight.BOLD, size=15, color=colores["texto"]),
                                ft.Text(f"Desde {fecha_inicio}", size=12, color=colores["texto_secundario"]),
                            ], expand=True, spacing=2),
                            ft.IconButton(
                                icon="delete_outline", 
                                icon_color=colores["texto_secundario"],
                                icon_size=20,
                                tooltip="Eliminar",
                                on_click=lambda e, x=id_aho: borrar_ahorro(x)
                            )
                        ], alignment=ft.MainAxisAlignment.SPACE_BETWEEN),
                        ft.Divider(height=5, color="transparent"),
                        ft.Row([
                            ft.Column([
                                ft.Text("Ahorrado", size=11, color=colores["texto_secundario"]),
                                ft.Text(f"${monto_actual:,.0f}", size=14, weight=ft.FontWeight.BOLD, color=colores["teal"]),
                            ]),
                            ft.Column([
                                ft.Text("Falta", size=11, color=colores["texto_secundario"]),
                                ft.Text(f"${falta:,.0f}", size=14, weight=ft.FontWeight.BOLD, color=colores["naranja"]),
                            ]),
                            ft.Column([
                                ft.Text("Meta", size=11, color=colores["texto_secundario"]),
                                ft.Text(f"${meta:,.0f}", size=14, weight=ft.FontWeight.BOLD, color=colores["texto"]),
                            ]),
                        ], alignment=ft.MainAxisAlignment.SPACE_AROUND),
                        ft.ProgressBar(value=porcentaje/100, color=colores["teal"], bgcolor=colores["teal_bg"]),
                        ft.Text(f"{porcentaje:.1f}% completado", size=11, color=colores["teal"], text_align=ft.TextAlign.CENTER),
                        ft.Row([
                            ft.ElevatedButton(
                                "Agregar",
                                icon="add",
                                on_click=lambda e, x=id_aho: abrir_agregar_monto(x),
                                bgcolor=colores["teal"],
                                color="white",
                                expand=True
                            ),
                            ft.ElevatedButton(
                                "Retirar",
                                icon="remove",
                                on_click=lambda e, x=id_aho: abrir_retirar_monto(x),
                                bgcolor=colores["rojo"],
                                color="white",
                                expand=True
                            ),
                        ], spacing=10)
                    ], spacing=8),
                    padding=12,
                    border_radius=12,
                    bgcolor=colores["tarjeta"],
                    border=ft.border.all(1, colores["borde"]),
                    shadow=ft.BoxShadow(spread_radius=0, blur_radius=4, color="black12", offset=ft.Offset(0, 2))
                )
                lista_ahorros.controls.append(item)
        
        return ft.Column([header, lista_ahorros], spacing=0, expand=True)
    
    def crear_vista_bancos():
        """Crea la vista de cuentas bancarias"""
        colores = get_colores()
        lista_bancos = ft.ListView(spacing=10, padding=10, expand=True)
        
        cuentas = db.obtener_cuentas_bancarias()
        total_saldo = db.obtener_saldo_total_bancos()
        
        # Header con total
        header = ft.Container(
            content=ft.Column([
                ft.Text("🏦 Mis Cuentas Bancarias", size=20, weight=ft.FontWeight.BOLD, color=colores["texto"]),
                ft.Divider(height=10, color="transparent"),
                ft.Row([
                    ft.Text("Saldo total:", size=16, color=colores["texto_secundario"]),
                    ft.Text(f"${total_saldo:,.0f}", size=24, weight=ft.FontWeight.BOLD, color=colores["cyan"])
                ], alignment=ft.MainAxisAlignment.SPACE_BETWEEN)
            ]),
            padding=20,
            bgcolor=colores["cyan_bg"],
            border_radius=15,
            margin=10
        )
        
        if not cuentas:
            lista_bancos.controls.append(
                ft.Container(
                    content=ft.Text("No tienes cuentas registradas.\n¡Agrega tus cuentas bancarias!", 
                                   italic=True, text_align=ft.TextAlign.CENTER, size=14, color=colores["texto_secundario"]),
                    padding=40
                )
            )
        else:
            for cuenta in cuentas:
                # cuenta = (id, nombre_banco, tipo_cuenta, saldo, limite_credito, fecha_creacion, activa)
                id_cuenta, nombre_banco, tipo_cuenta, saldo, limite_credito, fecha_creacion, activa = cuenta
                
                # Iconos y colores según tipo de cuenta
                iconos = {
                    "debito": ("payment", colores["azul"]),
                    "credito": ("credit_card", colores["naranja"]),
                    "ahorro": ("savings", colores["verde"]),
                    "inversion": ("trending_up", colores["purple"])
                }
                icono, color = iconos.get(tipo_cuenta, ("account_balance", colores["cyan"]))
                
                # Mostrar información adicional para tarjetas de crédito
                info_adicional = ""
                if tipo_cuenta == "credito" and limite_credito > 0:
                    disponible_credito = limite_credito - abs(saldo)
                    info_adicional = f"Disponible: ${disponible_credito:,.0f} de ${limite_credito:,.0f}"
                
                item = ft.Container(
                    content=ft.Column([
                        ft.Row([
                            ft.Icon(icono, color=color, size=28),
                            ft.Column([
                                ft.Text(nombre_banco, weight=ft.FontWeight.BOLD, size=15, color=colores["texto"]),
                                ft.Text(f"{tipo_cuenta.capitalize()} · {fecha_creacion}", size=12, color=colores["texto_secundario"]),
                            ], expand=True, spacing=2),
                            ft.IconButton(
                                icon="delete_outline", 
                                icon_color=colores["texto_secundario"],
                                icon_size=20,
                                tooltip="Eliminar",
                                on_click=lambda e, x=id_cuenta: borrar_cuenta_bancaria(x)
                            )
                        ], alignment=ft.MainAxisAlignment.SPACE_BETWEEN),
                        ft.Divider(height=5, color="transparent"),
                        ft.Container(
                            content=ft.Column([
                                ft.Text("Saldo actual", size=12, color=colores["texto_secundario"]),
                                ft.Text(f"${saldo:,.0f}", size=24, weight=ft.FontWeight.BOLD, color=colores["cyan"]),
                                ft.Text(info_adicional, size=11, color=colores["texto_secundario"]) if info_adicional else ft.Container(),
                            ], horizontal_alignment=ft.CrossAxisAlignment.CENTER),
                            padding=10,
                            bgcolor=colores["cyan_bg"],
                            border_radius=8,
                        ),
                        ft.Divider(height=5, color="transparent"),
                        ft.Row([
                            ft.ElevatedButton(
                                "Depositar",
                                icon="add",
                                on_click=lambda e, x=id_cuenta: abrir_depositar_banco(x),
                                bgcolor=colores["verde"],
                                color="white",
                                expand=True
                            ),
                            ft.ElevatedButton(
                                "Retirar",
                                icon="remove",
                                on_click=lambda e, x=id_cuenta: abrir_retirar_banco(x),
                                bgcolor=colores["rojo"],
                                color="white",
                                expand=True
                            ),
                        ], spacing=10)
                    ], spacing=8),
                    padding=12,
                    border_radius=12,
                    bgcolor=colores["tarjeta"],
                    border=ft.border.all(1, colores["borde"]),
                    shadow=ft.BoxShadow(spread_radius=0, blur_radius=4, color="black12", offset=ft.Offset(0, 2))
                )
                lista_bancos.controls.append(item)
        
        return ft.Column([header, lista_bancos], spacing=0, expand=True)
    
    def exportar_excel_local(mes, anio):
        """Wrapper para la función de exportación de utils.py"""
        return exportar_movimientos_a_excel(db, mes, anio)
    
    def crear_vista_balance_mensual():
        """Crea la vista de balance mensual con gráficos"""
        colores = get_colores()
        ahora = datetime.datetime.now()
        mes_actual = ahora.month
        anio_actual = ahora.year
        
        ingresos_mes, gastos_mes = db.obtener_balance_mensual(mes_actual, anio_actual)
        total_subs = db.obtener_total_suscripciones()
        total_cuotas = db.obtener_total_cuotas_prestamos()
        total_creditos = db.obtener_cuotas_creditos_para_mes(mes_actual, anio_actual)
        balance_mes = ingresos_mes - gastos_mes - total_subs - total_cuotas - total_creditos
        
        meses = ["Ene", "Feb", "Mar", "Abr", "May", "Jun", "Jul", "Ago", "Sep", "Oct", "Nov", "Dic"]
        mes_nombre = meses[mes_actual - 1]
        
        # Obtener gastos por categoría para el gráfico
        gastos_categoria = db.obtener_gastos_por_categoria(mes_actual, anio_actual)
        
        # Colores para las categorías
        colores_cat = {
            "Comida": "#FF6384", "Transporte": "#36A2EB", "Servicios": "#FFCE56",
            "Ocio": "#4BC0C0", "Salud": "#9966FF", "Salario": "#2ECC71",
            "Compras": "#FF9F40", "Educación": "#E74C3C", "Otro": "#95A5A6"
        }
        
        def exportar_excel(e):
            exito, mensaje = exportar_excel_local(mes_actual, anio_actual)
            if exito:
                page.show_snack_bar(
                    ft.SnackBar(
                        content=ft.Text(f"✅ Excel exportado: {mensaje}"),
                        bgcolor=colores["verde"],
                        duration=5000
                    )
                )
            else:
                page.show_snack_bar(
                    ft.SnackBar(
                        content=ft.Text(f"❌ Error: {mensaje}"),
                        bgcolor=colores["rojo"],
                        duration=5000
                    )
                )
        
        # Crear gráfico de barras por categoría
        def crear_grafico_categorias():
            if not gastos_categoria:
                return ft.Container(
                    content=ft.Text("Sin gastos este mes", color=colores["texto_secundario"], italic=True),
                    padding=20,
                    alignment=ft.alignment.center
                )
            
            total_gastos = sum([g[1] for g in gastos_categoria])
            max_gasto = max([g[1] for g in gastos_categoria]) if gastos_categoria else 1
            
            barras = []
            for cat, monto in gastos_categoria:
                porcentaje = (monto / total_gastos * 100) if total_gastos > 0 else 0
                ancho_barra = (monto / max_gasto) if max_gasto > 0 else 0
                color = colores_cat.get(cat, "#95A5A6")
                
                barras.append(
                    ft.Container(
                        content=ft.Column([
                            ft.Row([
                                ft.Text(cat, size=12, weight=ft.FontWeight.W_500, expand=True, color=colores["texto"]),
                                ft.Text(f"${monto:,.0f}", size=12, weight=ft.FontWeight.BOLD, color=colores["texto"]),
                                ft.Text(f"({porcentaje:.1f}%)", size=11, color=colores["texto_secundario"]),
                            ]),
                            ft.Container(
                                content=ft.Container(
                                    width=ancho_barra * 280,
                                    height=20,
                                    bgcolor=color,
                                    border_radius=5,
                                ),
                                bgcolor=colores["borde"],
                                border_radius=5,
                                width=280,
                                height=20,
                            )
                        ], spacing=5),
                        padding=ft.padding.only(bottom=10)
                    )
                )
            
            return ft.Container(
                content=ft.Column([
                    ft.Text("📊 Gastos por Categoría", size=16, weight=ft.FontWeight.BOLD, color=colores["texto"]),
                    ft.Divider(height=10, color="transparent"),
                    *barras
                ]),
                padding=15,
                bgcolor=colores["gris_bg"],
                border_radius=12,
                margin=ft.margin.only(top=10, bottom=10)
            )
        
        # Crear mini gráfico de tendencia
        def crear_tendencia_mensual():
            datos_meses = db.obtener_balance_ultimos_meses(6)
            
            if not datos_meses:
                return ft.Container()
            
            max_valor = max([max(d["ingresos"], d["gastos"]) for d in datos_meses]) if datos_meses else 1
            
            barras_tendencia = []
            for d in datos_meses:
                altura_ing = (d["ingresos"] / max_valor * 60) if max_valor > 0 else 0
                altura_gas = (d["gastos"] / max_valor * 60) if max_valor > 0 else 0
                
                barras_tendencia.append(
                    ft.Column([
                        ft.Row([
                            ft.Container(width=15, height=altura_ing, bgcolor=colores["verde"], border_radius=3),
                            ft.Container(width=15, height=altura_gas, bgcolor=colores["rojo"], border_radius=3),
                        ], spacing=2, alignment=ft.MainAxisAlignment.CENTER),
                        ft.Text(d["mes"], size=10, color=colores["texto_secundario"])
                    ], horizontal_alignment=ft.CrossAxisAlignment.CENTER, spacing=5)
                )
            
            return ft.Container(
                content=ft.Column([
                    ft.Text("📈 Tendencia 6 Meses", size=16, weight=ft.FontWeight.BOLD, color=colores["texto"]),
                    ft.Row([
                        ft.Row([ft.Container(width=10, height=10, bgcolor=colores["verde"], border_radius=2), ft.Text("Ingresos", size=10, color=colores["texto"])]),
                        ft.Row([ft.Container(width=10, height=10, bgcolor=colores["rojo"], border_radius=2), ft.Text("Gastos", size=10, color=colores["texto"])]),
                    ], spacing=20),
                    ft.Divider(height=10, color="transparent"),
                    ft.Row(barras_tendencia, alignment=ft.MainAxisAlignment.SPACE_AROUND),
                ]),
                padding=15,
                bgcolor=colores["azul_bg"],
                border_radius=12,
                margin=ft.margin.only(top=10)
            )
        
        return ft.Column([
            ft.Container(
                content=ft.Column([
                    ft.Row([
                        ft.Text(f"📊 Balance de {mes_nombre} {anio_actual}", size=20, weight=ft.FontWeight.BOLD, expand=True, color=colores["texto"]),
                        ft.IconButton(
                            icon="download",
                            icon_color=colores["verde"],
                            tooltip="Exportar a Excel",
                            on_click=exportar_excel,
                            icon_size=28
                        )
                    ], alignment=ft.MainAxisAlignment.SPACE_BETWEEN),
                    ft.Divider(height=10, color="transparent"),
                    # Resumen en cards
                    ft.Row([
                        ft.Container(
                            content=ft.Column([
                                ft.Icon("trending_up", color=colores["verde"], size=24),
                                ft.Text("Ingresos", size=11, color=colores["texto_secundario"]),
                                ft.Text(f"${ingresos_mes:,.0f}", size=16, weight=ft.FontWeight.BOLD, color=colores["verde"]),
                            ], horizontal_alignment=ft.CrossAxisAlignment.CENTER, spacing=2),
                            padding=12,
                            bgcolor=colores["verde_bg"],
                            border_radius=10,
                            expand=True
                        ),
                        ft.Container(
                            content=ft.Column([
                                ft.Icon("trending_down", color=colores["rojo"], size=24),
                                ft.Text("Gastos", size=11, color=colores["texto_secundario"]),
                                ft.Text(f"${gastos_mes:,.0f}", size=16, weight=ft.FontWeight.BOLD, color=colores["rojo"]),
                            ], horizontal_alignment=ft.CrossAxisAlignment.CENTER, spacing=2),
                            padding=12,
                            bgcolor=colores["rojo_bg"],
                            border_radius=10,
                            expand=True
                        ),
                    ], spacing=10),
                    ft.Divider(height=10, color="transparent"),
                    ft.Row([
                        ft.Container(
                            content=ft.Column([
                                ft.Text("Suscripciones", size=10, color=colores["texto_secundario"]),
                                ft.Text(f"${total_subs:,.0f}", size=14, weight=ft.FontWeight.BOLD, color=colores["naranja"]),
                            ], horizontal_alignment=ft.CrossAxisAlignment.CENTER, spacing=2),
                            padding=10,
                            bgcolor=colores["naranja_bg"],
                            border_radius=8,
                            expand=True
                        ),
                        ft.Container(
                            content=ft.Column([
                                ft.Text("Préstamos", size=10, color=colores["texto_secundario"]),
                                ft.Text(f"${total_cuotas:,.0f}", size=14, weight=ft.FontWeight.BOLD, color=colores["purple"]),
                            ], horizontal_alignment=ft.CrossAxisAlignment.CENTER, spacing=2),
                            padding=10,
                            bgcolor=colores["purple_bg"],
                            border_radius=8,
                            expand=True
                        ),
                        ft.Container(
                            content=ft.Column([
                                ft.Text("Créditos", size=10, color=colores["texto_secundario"]),
                                ft.Text(f"${total_creditos:,.0f}", size=14, weight=ft.FontWeight.BOLD, color=colores["indigo"]),
                            ], horizontal_alignment=ft.CrossAxisAlignment.CENTER, spacing=2),
                            padding=10,
                            bgcolor=colores["indigo_bg"],
                            border_radius=8,
                            expand=True
                        ),
                    ], spacing=8),
                    ft.Divider(height=15, color="transparent"),
                    # Balance final
                    ft.Container(
                        content=ft.Column([
                            ft.Text("💰 Balance Final del Mes", size=14, color=colores["texto_secundario"]),
                            ft.Text(f"${balance_mes:,.0f}", size=32, weight=ft.FontWeight.BOLD, 
                                   color=colores["verde"] if balance_mes >= 0 else colores["rojo"]),
                        ], horizontal_alignment=ft.CrossAxisAlignment.CENTER),
                        padding=20,
                        bgcolor=colores["tarjeta"],
                        border_radius=15,
                        border=ft.border.all(2, colores["verde"] if balance_mes >= 0 else colores["rojo"]),
                        shadow=ft.BoxShadow(spread_radius=1, blur_radius=8, color="black12", offset=ft.Offset(0, 2))
                    ),
                    # Gráfico de categorías
                    crear_grafico_categorias(),
                    # Tendencia mensual
                    crear_tendencia_mensual(),
                ]),
                padding=15,
                expand=True
            )
        ], spacing=0, expand=True, scroll=ft.ScrollMode.AUTO)
    
    def crear_resumen_balance():
        """Crea el widget de resumen de balance"""
        colores = get_colores()
        return ft.Container(
            content=ft.Column([
                ft.Text("Balance Total", size=14, color=colores["texto_secundario"], weight=ft.FontWeight.W_500),
                txt_balance_total,
                ft.Divider(height=5, color="transparent"),
                ft.Row([
                    ft.Container(
                        content=ft.Column([
                            ft.Icon("arrow_upward", color=colores["verde"], size=18),
                            ft.Text("Ingresos", size=11, color=colores["texto_secundario"]),
                            txt_ingresos
                        ], horizontal_alignment=ft.CrossAxisAlignment.CENTER, spacing=2),
                        padding=8,
                        bgcolor=colores["verde_bg"],
                        border_radius=8,
                        expand=True
                    ),
                    ft.Container(
                        content=ft.Column([
                            ft.Icon("arrow_downward", color=colores["rojo"], size=18),
                            ft.Text("Gastos", size=11, color=colores["texto_secundario"]),
                            txt_gastos
                        ], horizontal_alignment=ft.CrossAxisAlignment.CENTER, spacing=2),
                        padding=8,
                        bgcolor=colores["rojo_bg"],
                        border_radius=8,
                        expand=True
                    ),
                ], spacing=8),
                ft.Divider(height=5, color="transparent"),
                ft.Row([
                    ft.Container(
                        content=ft.Column([
                            ft.Icon("subscriptions", color=colores["naranja"], size=18),
                            ft.Text("Suscripciones", size=11, color=colores["texto_secundario"]),
                            txt_suscripciones
                        ], horizontal_alignment=ft.CrossAxisAlignment.CENTER, spacing=2),
                        padding=8,
                        bgcolor=colores["naranja_bg"],
                        border_radius=8,
                        expand=True
                    ),
                    ft.Container(
                        content=ft.Column([
                            ft.Icon("account_balance", color=colores["purple"], size=18),
                            ft.Text("Préstamos", size=11, color=colores["texto_secundario"]),
                            txt_prestamos
                        ], horizontal_alignment=ft.CrossAxisAlignment.CENTER, spacing=2),
                        padding=8,
                        bgcolor=colores["purple_bg"],
                        border_radius=8,
                        expand=True
                    ),
                ], spacing=8),
                ft.Divider(height=5, color="transparent"),
                ft.Row([
                    ft.Container(
                        content=ft.Column([
                            ft.Icon("credit_card", color=colores["indigo"], size=18),
                            ft.Text("Créditos", size=11, color=colores["texto_secundario"]),
                            txt_creditos
                        ], horizontal_alignment=ft.CrossAxisAlignment.CENTER, spacing=2),
                        padding=8,
                        bgcolor=colores["indigo_bg"],
                        border_radius=8,
                        expand=True
                    ),
                    ft.Container(
                        content=ft.Column([
                            ft.Icon("savings", color=colores["teal"], size=18),
                            ft.Text("Ahorros", size=11, color=colores["texto_secundario"]),
                            txt_ahorros
                        ], horizontal_alignment=ft.CrossAxisAlignment.CENTER, spacing=2),
                        padding=8,
                        bgcolor=colores["teal_bg"],
                        border_radius=8,
                        expand=True
                    ),
                ], spacing=8),
                ft.Divider(height=5, color="transparent"),
                ft.Row([
                    ft.Container(
                        content=ft.Column([
                            ft.Icon("account_balance", color=colores["cyan"], size=18),
                            ft.Text("En Bancos", size=11, color=colores["texto_secundario"]),
                            txt_bancos
                        ], horizontal_alignment=ft.CrossAxisAlignment.CENTER, spacing=2),
                        padding=8,
                        bgcolor=colores["cyan_bg"],
                        border_radius=8,
                        expand=True
                    ),
                    ft.Container(
                        content=ft.Column([
                            ft.Icon("account_balance_wallet", color=colores["azul"], size=18),
                            ft.Text("Disponible", size=11, color=colores["texto_secundario"]),
                            txt_disponible
                        ], horizontal_alignment=ft.CrossAxisAlignment.CENTER, spacing=2),
                        padding=8,
                        bgcolor=colores["azul_bg"],
                        border_radius=8,
                        expand=True
                    ),
                ], spacing=8),
            ], horizontal_alignment=ft.CrossAxisAlignment.CENTER, spacing=5),
            padding=15,
            margin=10,
            bgcolor=colores["tarjeta"],
            border_radius=15,
            shadow=ft.BoxShadow(spread_radius=0, blur_radius=8, color="black12", offset=ft.Offset(0, 2))
        )

    def guardar_movimiento(e):
        # Limpiar errores previos
        input_desc.error_text = None
        input_monto.error_text = None
        
        # Validar campos vacíos
        if not input_desc.value or not input_monto.value:
            input_desc.error_text = "Requerido" if not input_desc.value else None
            input_monto.error_text = "Requerido" if not input_monto.value else None
            page.update()
            return
        
        # Validar formato de número
        try:
            monto = float(normalizar_texto_importe(input_monto.value))
        except ValueError:
            input_monto.error_text = "Debe ser un número válido"
            page.update()
            return
        
        # Validar monto positivo
        if monto <= 0:
            input_monto.error_text = "Debe ser mayor a 0"
            page.update()
            return

        medio_pago = dropdown_destino_movimiento.value or "efectivo"
        cuotas = 1
        if medio_pago == "tarjeta_credito":
            try:
                cuotas = int(cuotas_movimiento.value or "")
                if cuotas < 1 or cuotas > 120:
                    raise ValueError()
            except ValueError:
                cuotas_movimiento.error_text = "Ingresa entre 1 y 120 cuotas."
                page.update()
                return
        cuenta_id = None
        if medio_pago in ("banco", "tarjeta_credito"):
            if not dropdown_banco_movimiento.value:
                input_monto.error_text = (
                    "Registra una tarjeta en Cuentas Bancarias primero."
                    if medio_pago == "tarjeta_credito"
                    else "Registra una cuenta bancaria primero."
                )
                page.update()
                return
            try:
                cuenta_id = int(dropdown_banco_movimiento.value.split("_", 1)[1])
            except (ValueError, IndexError):
                input_monto.error_text = "Selecciona una cuenta válida."
                page.update()
                return

        if registro_editando[0] == "movimiento":
            if medio_pago == "tarjeta_credito":
                input_monto.error_text = "Para editar, usa efectivo o una cuenta bancaria."
                page.update()
                return
            exito, mensaje = db.editar_movimiento_financiero(
                registro_editando[1], dropdown_tipo.value, dropdown_cat.value,
                monto, input_desc.value, medio_pago, cuenta_id
            )
        else:
            exito, mensaje = db.registrar_movimiento_financiero(
                dropdown_tipo.value, dropdown_cat.value, monto, input_desc.value,
                medio_pago, cuenta_id, cuotas
            )
        if exito:
            # Limpiar campos y cerrar diálogo
            input_desc.value = ""
            input_monto.value = ""
            input_desc.error_text = None
            input_monto.error_text = None
            dropdown_banco_movimiento.visible = False
            cuotas_movimiento.value = "1"
            cuotas_movimiento.error_text = None
            cuotas_movimiento.visible = False
            bottom_sheet_movimiento.open = False
            registro_editando[0] = None
            registro_editando[1] = None
            actualizar_vista()
        else:
            input_monto.error_text = mensaje
            page.update()
    
    def guardar_suscripcion(e):
        input_sub_nombre.error_text = None
        input_sub_monto.error_text = None
        input_sub_dia.error_text = None
        
        if not input_sub_nombre.value or not input_sub_monto.value or not input_sub_dia.value:
            input_sub_nombre.error_text = "Requerido" if not input_sub_nombre.value else None
            input_sub_monto.error_text = "Requerido" if not input_sub_monto.value else None
            input_sub_dia.error_text = "Requerido" if not input_sub_dia.value else None
            page.update()
            return
        
        try:
            monto = float(normalizar_texto_importe(input_sub_monto.value))
            dia = int(input_sub_dia.value)
        except ValueError:
            input_sub_monto.error_text = "Debe ser un número"
            page.update()
            return
        
        if monto <= 0:
            input_sub_monto.error_text = "Debe ser mayor a 0"
            page.update()
            return
        
        if dia < 1 or dia > 31:
            input_sub_dia.error_text = "Debe estar entre 1 y 31"
            page.update()
            return
        
        if db.agregar_suscripcion(input_sub_nombre.value, monto, dia):
            input_sub_nombre.value = ""
            input_sub_monto.value = ""
            input_sub_dia.value = ""
            bottom_sheet_suscripcion.open = False
            actualizar_vista()
        else:
            input_sub_nombre.error_text = "Error al guardar"
            page.update()
    
    def guardar_prestamo(e):
        input_prest_banco.error_text = None
        input_prest_monto_total.error_text = None
        input_prest_cuota.error_text = None
        input_prest_dia.error_text = None
        
        if not input_prest_banco.value or not input_prest_monto_total.value or not input_prest_cuota.value or not input_prest_dia.value:
            input_prest_banco.error_text = "Requerido" if not input_prest_banco.value else None
            input_prest_monto_total.error_text = "Requerido" if not input_prest_monto_total.value else None
            input_prest_cuota.error_text = "Requerido" if not input_prest_cuota.value else None
            input_prest_dia.error_text = "Requerido" if not input_prest_dia.value else None
            page.update()
            return
        
        try:
            monto_total = float(normalizar_texto_importe(input_prest_monto_total.value))
            cuota = float(normalizar_texto_importe(input_prest_cuota.value))
            dia = int(input_prest_dia.value)
        except ValueError:
            input_prest_monto_total.error_text = "Debe ser un número"
            page.update()
            return
        
        if monto_total <= 0 or cuota <= 0:
            input_prest_monto_total.error_text = "Debe ser mayor a 0"
            input_prest_cuota.error_text = "Debe ser mayor a 0"
            page.update()
            return
        
        if dia < 1 or dia > 31:
            input_prest_dia.error_text = "Debe estar entre 1 y 31"
            page.update()
            return
        
        if db.agregar_prestamo(input_prest_banco.value, monto_total, cuota, dia):
            input_prest_banco.value = ""
            input_prest_monto_total.value = ""
            input_prest_cuota.value = ""
            input_prest_dia.value = ""
            bottom_sheet_prestamo.open = False
            actualizar_vista()
        else:
            input_prest_banco.error_text = "Error al guardar"
            page.update()
    
    def guardar_credito(e):
        input_credito_desc.error_text = None
        input_credito_banco.error_text = None
        input_credito_monto.error_text = None
        input_credito_meses.error_text = None
        input_credito_interes.error_text = None
        
        if not input_credito_desc.value or not input_credito_banco.value or not input_credito_monto.value or not input_credito_meses.value:
            input_credito_desc.error_text = "Requerido" if not input_credito_desc.value else None
            input_credito_banco.error_text = "Requerido" if not input_credito_banco.value else None
            input_credito_monto.error_text = "Requerido" if not input_credito_monto.value else None
            input_credito_meses.error_text = "Requerido" if not input_credito_meses.value else None
            page.update()
            return
        
        try:
            monto = float(normalizar_texto_importe(input_credito_monto.value))
            meses = int(input_credito_meses.value)
            tasa_interes = float(input_credito_interes.value) if input_credito_interes.value else 0
        except ValueError:
            input_credito_monto.error_text = "Debe ser un número"
            page.update()
            return
        
        if monto <= 0 or meses <= 0:
            input_credito_monto.error_text = "Debe ser mayor a 0" if monto <= 0 else None
            input_credito_meses.error_text = "Debe ser mayor a 0" if meses <= 0 else None
            page.update()
            return
        
        if tasa_interes < 0:
            input_credito_interes.error_text = "No puede ser negativo"
            page.update()
            return
        
        if db.agregar_credito(input_credito_desc.value, input_credito_banco.value, monto, meses, tasa_interes):
            input_credito_desc.value = ""
            input_credito_banco.value = ""
            input_credito_monto.value = ""
            input_credito_meses.value = ""
            input_credito_interes.value = "0"
            bottom_sheet_credito.open = False
            actualizar_vista()
        else:
            input_credito_desc.error_text = "Error al guardar"
            page.update()
    
    def guardar_ahorro(e):
        input_ahorro_nombre.error_text = None
        input_ahorro_meta.error_text = None
        
        if not input_ahorro_nombre.value or not input_ahorro_meta.value:
            input_ahorro_nombre.error_text = "Requerido" if not input_ahorro_nombre.value else None
            input_ahorro_meta.error_text = "Requerido" if not input_ahorro_meta.value else None
            page.update()
            return
        
        try:
            meta = float(normalizar_texto_importe(input_ahorro_meta.value))
        except ValueError:
            input_ahorro_meta.error_text = "Debe ser un número"
            page.update()
            return
        
        if meta <= 0:
            input_ahorro_meta.error_text = "Debe ser mayor a 0"
            page.update()
            return

        try:
            aporte = float(normalizar_texto_importe(aporte_inicial_ahorro.value) or 0)
        except ValueError:
            aporte_inicial_ahorro.error_text = "Monto inválido"
            page.update()
            return
        if aporte < 0 or aporte > meta:
            aporte_inicial_ahorro.error_text = "Debe estar entre 0 y la meta"
            page.update()
            return
        if aporte > 0 and registro_editando[0] != "ahorro" and not origen_ahorro.value:
            origen_ahorro.error_text = "Selecciona efectivo o una cuenta."
            page.update()
            return

        if registro_editando[0] == "ahorro":
            if db.editar_ahorro(registro_editando[1], input_ahorro_nombre.value, meta):
                registro_editando[:] = [None, None]
                bottom_sheet_ahorro.open = False
                actualizar_vista()
            return
        
        if db.agregar_ahorro(input_ahorro_nombre.value, meta, aporte, cuenta_origen_ahorro(origen_ahorro)):
            input_ahorro_nombre.value = ""
            input_ahorro_meta.value = ""
            aporte_inicial_ahorro.value = ""
            bottom_sheet_ahorro.open = False
            actualizar_vista()
        else:
            aporte_inicial_ahorro.error_text = "No se pudo guardar. Revisa el saldo de la cuenta."
            page.update()
    
    def guardar_cuenta_bancaria(e):
        input_banco_nombre.error_text = None
        input_banco_saldo.error_text = None
        input_banco_limite.error_text = None
        
        if not input_banco_nombre.value:
            input_banco_nombre.error_text = "Requerido"
            page.update()
            return
        
        try:
            saldo = float(normalizar_texto_importe(input_banco_saldo.value)) if input_banco_saldo.value else 0
            limite = float(normalizar_texto_importe(input_banco_limite.value)) if input_banco_limite.value else 0
        except ValueError:
            input_banco_saldo.error_text = "Debe ser un número"
            page.update()
            return
        
        if db.agregar_cuenta_bancaria(input_banco_nombre.value, dropdown_tipo_cuenta.value, saldo, limite):
            input_banco_nombre.value = ""
            input_banco_saldo.value = "0"
            input_banco_limite.value = "0"
            dropdown_tipo_cuenta.value = "debito"
            bottom_sheet_banco.open = False
            actualizar_vista()
        else:
            input_banco_nombre.error_text = "Error al guardar"
            page.update()

    def borrar_movimiento(id_mov):
        if db.borrar_movimiento(id_mov):
            actualizar_vista()
    
    def borrar_suscripcion(id_sub):
        if db.borrar_suscripcion(id_sub):
            actualizar_vista()
    
    def borrar_prestamo(id_pres):
        if db.borrar_prestamo(id_pres):
            actualizar_vista()
    
    def borrar_ahorro(id_aho):
        if db.borrar_ahorro(id_aho):
            actualizar_vista()
    
    def borrar_credito(id_cred):
        if db.borrar_credito(id_cred):
            actualizar_vista()
    
    credito_id_pago = [None]
    credito_es_abono = [False]
    resumen_pago_credito = ft.Text(color=colores["texto"], size=16, weight=ft.FontWeight.BOLD)
    monto_abono_credito = ft.TextField(
        label="Monto del abono", keyboard_type=ft.KeyboardType.NUMBER,
        on_change=formatear_campo_importe, visible=False,
    )

    def registrar_pago_credito_directo(id_cred, abono=False):
        info_credito = db.detalle_saldo_credito(id_cred)
        if not info_credito:
            return
        nombre, cuota, total, abonado = info_credito
        pendiente = max(0, total - abonado)
        credito_es_abono[0] = abono
        resumen_pago_credito.value = f"{nombre}\nPendiente: ${pendiente:,.0f} · Cuota: ${cuota:,.0f}"
        monto_abono_credito.value = ""
        monto_abono_credito.error_text = None
        monto_abono_credito.visible = abono

        cuentas_pago = [
            cuenta for cuenta in db.obtener_cuentas_bancarias()
            if cuenta[2] in ("debito", "ahorro", "inversion")
        ]
        dropdown_credito_cuenta_pago.options = [
            ft.dropdown.Option("efectivo", "Efectivo"),
            *[ft.dropdown.Option(str(cuenta[0]), f"{cuenta[1]} ({cuenta[2]})") for cuenta in cuentas_pago],
        ]
        dropdown_credito_cuenta_pago.value = None
        dropdown_credito_cuenta_pago.error_text = None
        credito_id_pago[0] = id_cred
        bottom_sheet_pago_credito.open = True
        page.update()

    def confirmar_pago_credito(e):
        if not dropdown_credito_cuenta_pago.value:
            dropdown_credito_cuenta_pago.error_text = "Selecciona la cuenta de pago."
            page.update()
            return

        origen = dropdown_credito_cuenta_pago.value
        cuenta_id = None if origen == "efectivo" else int(origen)
        monto = None
        if credito_es_abono[0]:
            try:
                monto = float(normalizar_texto_importe(monto_abono_credito.value))
                detalle = db.detalle_saldo_credito(credito_id_pago[0])
                if monto <= 0 or not detalle or monto > detalle[2] - detalle[3]:
                    raise ValueError()
            except (ValueError, TypeError):
                monto_abono_credito.error_text = "Ingresa un monto válido hasta el saldo pendiente."
                page.update()
                return
        if db.registrar_pago_credito(credito_id_pago[0], cuenta_id, monto):
            bottom_sheet_pago_credito.open = False
            actualizar_vista()
            page.show_snack_bar(ft.SnackBar(content=ft.Text("Abono registrado" if credito_es_abono[0] else "Pago registrado"), bgcolor=get_colores()["verde"]))
        else:
            dropdown_credito_cuenta_pago.error_text = "No se pudo registrar el pago. Revisa las cuentas."
            page.update()
    
    def borrar_cuenta_bancaria(id_cuenta):
        if db.borrar_cuenta_bancaria(id_cuenta):
            actualizar_vista()

    # --- Elementos de Navegación y Estructura ---
    
    # Campos para suscripciones
    input_sub_nombre = ft.TextField(
        label="Nombre",
        hint_text="Ej: Netflix, Spotify...",
        color=colores["texto"],
        text_size=16,
        border_color="orange700",
        focused_border_color="orange900"
    )
    input_sub_monto = ft.TextField(
        label="Monto mensual",
        keyboard_type=ft.KeyboardType.NUMBER,
        color=colores["texto"],
        text_size=16,
        border_color="orange700",
        focused_border_color="orange900"
    )
    input_sub_dia = ft.TextField(
        label="Día de cobro (1-31)",
        keyboard_type=ft.KeyboardType.NUMBER,
        color=colores["texto"],
        text_size=16,
        border_color="orange700",
        focused_border_color="orange900"
    )
    
    # Campos para préstamos
    input_prest_banco = ft.TextField(
        label="Banco",
        hint_text="Ej: Banco Nacional, BBVA...",
        color=colores["texto"],
        text_size=16,
        border_color="purple700",
        focused_border_color="purple900"
    )
    input_prest_monto_total = ft.TextField(
        label="Monto total del préstamo",
        keyboard_type=ft.KeyboardType.NUMBER,
        color=colores["texto"],
        text_size=16,
        border_color="purple700",
        focused_border_color="purple900"
    )
    input_prest_cuota = ft.TextField(
        label="Cuota mensual",
        keyboard_type=ft.KeyboardType.NUMBER,
        color=colores["texto"],
        text_size=16,
        border_color="purple700",
        focused_border_color="purple900"
    )
    input_prest_dia = ft.TextField(
        label="Día de pago (1-31)",
        keyboard_type=ft.KeyboardType.NUMBER,
        color=colores["texto"],
        text_size=16,
        border_color="purple700",
        focused_border_color="purple900"
    )
    
    # Campo para registrar pago de préstamo
    input_pago_monto = ft.TextField(
        label="Monto del pago",
        keyboard_type=ft.KeyboardType.NUMBER,
        on_change=formatear_campo_importe,
        color=colores["texto"],
        text_size=16,
        border_color="purple700",
        focused_border_color="purple900"
    )
    
    # Campos para créditos
    input_credito_desc = ft.TextField(
        label="Descripción de la compra",
        hint_text="Ej: TV, Laptop, Refrigerador...",
        color=colores["texto"],
        text_size=16,
        border_color="indigo700",
        focused_border_color="indigo900"
    )
    input_credito_banco = ft.TextField(
        label="Banco/Tarjeta",
        hint_text="Ej: BBVA, Santander, Liverpool...",
        color=colores["texto"],
        text_size=16,
        border_color="indigo700",
        focused_border_color="indigo900"
    )
    input_credito_monto = ft.TextField(
        label="Monto total",
        keyboard_type=ft.KeyboardType.NUMBER,
        color=colores["texto"],
        text_size=16,
        border_color="indigo700",
        focused_border_color="indigo900"
    )
    input_credito_meses = ft.TextField(
        label="Plazo en meses",
        keyboard_type=ft.KeyboardType.NUMBER,
        color=colores["texto"],
        text_size=16,
        border_color="indigo700",
        focused_border_color="indigo900"
    )
    input_credito_interes = ft.TextField(
        label="Tasa de interés mensual % (0 = sin intereses)",
        keyboard_type=ft.KeyboardType.NUMBER,
        hint_text="Ej: 0, 2.5, 3.8",
        value="0",
        color=colores["texto"],
        text_size=16,
        border_color="indigo700",
        focused_border_color="indigo900"
    )
    dropdown_credito_cuenta_pago = ft.Dropdown(
        label="Pagar desde",
        options=[],
        color=colores["texto"],
        border_color="indigo700",
    )
    
    # Campos para ahorros
    input_ahorro_nombre = ft.TextField(
        label="Nombre del ahorro",
        hint_text="Ej: Vacaciones, Auto, Casa...",
        color=colores["texto"],
        text_size=16,
        border_color="teal700",
        focused_border_color="teal900"
    )
    input_ahorro_meta = ft.TextField(
        label="Meta de ahorro",
        keyboard_type=ft.KeyboardType.NUMBER,
        color=colores["texto"],
        text_size=16,
        border_color="teal700",
        focused_border_color="teal900"
    )
    
    # Campo para agregar/retirar monto de ahorro
    input_monto_ahorro = ft.TextField(
        label="Monto",
        keyboard_type=ft.KeyboardType.NUMBER,
        color=colores["texto"],
        text_size=16,
        border_color="teal700",
        focused_border_color="teal900"
    )
    origen_ahorro = ft.Dropdown(label="Origen del aporte", hint_text="Selecciona una opción")
    origen_operacion_ahorro = ft.Dropdown(label="Origen / destino del dinero", hint_text="Selecciona una opción")

    def cargar_origen_ahorro(selector):
        opciones = [ft.dropdown.Option("efectivo", "Efectivo")]
        for cuenta in db.obtener_cuentas_bancarias():
            if "credit" not in str(cuenta[2]).lower().replace("é", "e"):
                opciones.append(ft.dropdown.Option(f"banco_{cuenta[0]}", f"{cuenta[1]} ({cuenta[2]})"))
        selector.options = opciones
        selector.value = None
        selector.error_text = None

    def cuenta_origen_ahorro(selector):
        valor = selector.value
        if not valor:
            return None
        return int(valor.split("_", 1)[1]) if valor.startswith("banco_") else None

    aporte_inicial_ahorro = ft.TextField(
        label="Aporte inicial (opcional)", keyboard_type=ft.KeyboardType.NUMBER,
        color=colores["texto"], on_change=formatear_campo_importe,
    )
    
    # Campos para cuentas bancarias
    input_banco_nombre = ft.TextField(
        label="Nombre del banco",
        hint_text="Ej: BBVA, Santander, Banorte...",
        color=colores["texto"],
        text_size=16,
        border_color="cyan900",
        focused_border_color="cyan900"
    )
    dropdown_tipo_cuenta = ft.Dropdown(
        label="Tipo de cuenta",
        options=[
            ft.dropdown.Option("debito", "Débito"),
            ft.dropdown.Option("credito", "Crédito"),
            ft.dropdown.Option("ahorro", "Ahorro"),
            ft.dropdown.Option("inversion", "Inversión"),
        ],
        value="debito",
        color=colores["texto"],
        border_color="cyan900"
    )
    input_banco_saldo = ft.TextField(
        label="Saldo inicial",
        keyboard_type=ft.KeyboardType.NUMBER,
        value="0",
        color=colores["texto"],
        text_size=16,
        border_color="cyan900",
        focused_border_color="cyan900"
    )
    input_banco_limite = ft.TextField(
        label="Límite de crédito (solo para tarjetas)",
        keyboard_type=ft.KeyboardType.NUMBER,
        value="0",
        color=colores["texto"],
        text_size=16,
        border_color="cyan900",
        focused_border_color="cyan900"
    )
    
    # Campo para depositar/retirar de cuenta bancaria
    input_monto_banco = ft.TextField(
        label="Monto",
        keyboard_type=ft.KeyboardType.NUMBER,
        color=colores["texto"],
        text_size=16,
        border_color="cyan900",
        focused_border_color="cyan900"
    )

    # Separador de miles en todos los campos de importes de la aplicación.
    campos_importe = [
        input_monto, input_sub_monto, input_prest_monto_total, input_prest_cuota,
        input_pago_monto, input_credito_monto, input_ahorro_meta, input_monto_ahorro,
        input_banco_saldo, input_banco_limite, input_monto_banco,
    ]
    for campo_importe in campos_importe:
        campo_importe.on_change = formatear_campo_importe
        if campo_importe.value:
            campo_importe.value = formatear_texto_importe(campo_importe.value)
    campos_texto_app = [
        input_desc, input_monto, input_busqueda, input_sub_nombre, input_sub_monto,
        input_sub_dia, input_prest_banco, input_prest_monto_total, input_prest_cuota,
        input_prest_dia, input_pago_monto, input_credito_desc, input_credito_banco,
        input_credito_monto, input_credito_meses, input_credito_interes,
        input_ahorro_nombre, input_ahorro_meta, input_monto_ahorro,
        input_banco_nombre, input_banco_saldo, input_banco_limite, input_monto_banco,
        input_pin_actual_cambio, input_pin_nuevo_cambio, *pin_inputs,
    ]

    # Dialogo para agregar movimiento
    bottom_sheet_movimiento = ft.BottomSheet(
        ft.Container(
            ft.Column(
                [
                    ft.Text("💸 Agregar Movimiento", size=20, weight=ft.FontWeight.BOLD),
                    dropdown_tipo,
                    dropdown_destino_movimiento,
                    dropdown_banco_movimiento,
                    cuotas_movimiento,
                    dropdown_cat,
                    input_desc,
                    input_monto,
                    ft.ElevatedButton("Guardar", on_click=guardar_movimiento, width=float("inf"))
                ],
                tight=True,
                spacing=15,
                scroll=ft.ScrollMode.AUTO
            ),
            padding=20,
            border_radius=ft.border_radius.only(top_left=20, top_right=20)
        ),
        is_scroll_controlled=True,
        use_safe_area=True
    )
    
    # Dialogo para agregar suscripción
    bottom_sheet_suscripcion = ft.BottomSheet(
        ft.Container(
            ft.Column(
                [
                    ft.Text("📆 Agregar Suscripción", size=20, weight=ft.FontWeight.BOLD),
                    input_sub_nombre,
                    input_sub_monto,
                    input_sub_dia,
                    ft.ElevatedButton("Guardar", on_click=guardar_suscripcion, width=float("inf"))
                ],
                tight=True,
                spacing=15,
                scroll=ft.ScrollMode.AUTO
            ),
            padding=20,
            border_radius=ft.border_radius.only(top_left=20, top_right=20)
        ),
        is_scroll_controlled=True,
        use_safe_area=True
    )
    
    # Dialogo para agregar préstamo
    bottom_sheet_prestamo = ft.BottomSheet(
        ft.Container(
            ft.Column(
                [
                    ft.Text("🏦 Agregar Préstamo", size=20, weight=ft.FontWeight.BOLD),
                    input_prest_banco,
                    input_prest_monto_total,
                    input_prest_cuota,
                    input_prest_dia,
                    ft.ElevatedButton("Guardar", on_click=guardar_prestamo, width=float("inf"))
                ],
                tight=True,
                spacing=15,
                scroll=ft.ScrollMode.AUTO
            ),
            padding=20,
            border_radius=ft.border_radius.only(top_left=20, top_right=20)
        ),
        is_scroll_controlled=True,
        use_safe_area=True
    )
    
    # Dialogo para agregar compra a crédito
    bottom_sheet_credito = ft.BottomSheet(
        ft.Container(
            ft.Column(
                [
                    ft.Text("💳 Agregar Compra a Crédito", size=20, weight=ft.FontWeight.BOLD),
                    input_credito_desc,
                    input_credito_banco,
                    input_credito_monto,
                    input_credito_meses,
                    input_credito_interes,
                    ft.Text("ℹ️ Si es sin intereses, deja el campo en 0", size=11, color="grey600", italic=True),
                    ft.ElevatedButton("Guardar", on_click=guardar_credito, width=float("inf"))
                ],
                tight=True,
                spacing=12,
                scroll=ft.ScrollMode.AUTO
            ),
            padding=20,
            border_radius=ft.border_radius.only(top_left=20, top_right=20)
        ),
        is_scroll_controlled=True,
        use_safe_area=True
    )

    bottom_sheet_pago_credito = ft.BottomSheet(
        ft.Container(
            ft.Column(
                [
                    ft.Row([
                        ft.Icon("credit_card", color=get_colores()["indigo"], size=28),
                        ft.Text("Pago de crédito", size=20, weight=ft.FontWeight.BOLD, color=get_colores()["texto"]),
                    ]),
                    ft.Container(content=resumen_pago_credito, padding=14,
                                 bgcolor=get_colores()["indigo_bg"], border_radius=12),
                    ft.Text("Elige cómo pagas y reduce el saldo pendiente.", color=get_colores()["texto_secundario"]),
                    monto_abono_credito,
                    dropdown_credito_cuenta_pago,
                    ft.ElevatedButton(
                        "Confirmar pago",
                        on_click=confirmar_pago_credito,
                        bgcolor=get_colores()["indigo"], color="white",
                        width=float("inf"),
                    ),
                ],
                tight=True,
                spacing=15,
                scroll=ft.ScrollMode.AUTO,
            ),
            padding=20,
            bgcolor=get_colores()["tarjeta"],
            border_radius=ft.border_radius.only(top_left=20, top_right=20),
        ),
        is_scroll_controlled=True,
        use_safe_area=True,
    )

    bottom_sheet_cambiar_pin = ft.BottomSheet(
        ft.Container(
            ft.Column([
                ft.Text("🔐 Cambiar PIN de seguridad", size=20, weight=ft.FontWeight.BOLD, color=colores["texto"]),
                input_pin_actual_cambio,
                input_pin_nuevo_cambio,
                dropdown_pregunta_cambio_pin,
                input_respuesta_cambio_pin,
                ft.ElevatedButton("Confirmar cambio", on_click=confirmar_cambio_pin, width=float("inf")),
            ], tight=True, spacing=15, scroll=ft.ScrollMode.AUTO),
            padding=20,
            bgcolor=colores["tarjeta"],
            border_radius=ft.border_radius.only(top_left=20, top_right=20),
        ),
        is_scroll_controlled=True,
        use_safe_area=True,
    )
    
    # Variable para almacenar el ID del préstamo al registrar pago
    prestamo_id_pago = [None]
    saldo_prestamo_pago = [0]

    def pagar_cuota_prestamo(id_prestamo, monto):
        if monto <= 0:
            return
        if db.registrar_pago_prestamo(id_prestamo, monto):
            actualizar_vista()
            page.show_snack_bar(ft.SnackBar(
                content=ft.Text(f"Cuota pagada: ${monto:,.0f}"), bgcolor=get_colores()["verde"]
            ))
        else:
            page.show_snack_bar(ft.SnackBar(content=ft.Text("No se pudo registrar el pago."), bgcolor="red"))
    
    # Dialogo para registrar pago de préstamo
    bottom_sheet_pago_prestamo = ft.BottomSheet(
        ft.Container(
            ft.Column(
                [
                    ft.Text("Abonar al préstamo", size=20, weight=ft.FontWeight.BOLD),
                    input_pago_monto,
                    ft.ElevatedButton("Confirmar Pago", on_click=lambda e: registrar_pago(e), width=float("inf"))
                ],
                tight=True,
                spacing=15,
                scroll=ft.ScrollMode.AUTO
            ),
            padding=20,
            border_radius=ft.border_radius.only(top_left=20, top_right=20)
        ),
        is_scroll_controlled=True,
        use_safe_area=True
    )
    
    def abrir_registrar_pago(id_prestamo, saldo):
        prestamo_id_pago[0] = id_prestamo
        saldo_prestamo_pago[0] = saldo
        input_pago_monto.value = ""
        input_pago_monto.error_text = None
        bottom_sheet_pago_prestamo.open = True
        page.update()
    
    def registrar_pago(e):
        input_pago_monto.error_text = None
        
        if not input_pago_monto.value:
            input_pago_monto.error_text = "Requerido"
            page.update()
            return
        
        try:
            monto = float(normalizar_texto_importe(input_pago_monto.value))
        except ValueError:
            input_pago_monto.error_text = "Debe ser un número"
            page.update()
            return
        
        if monto <= 0:
            input_pago_monto.error_text = "Debe ser mayor a 0"
            page.update()
            return

        if monto > saldo_prestamo_pago[0]:
            input_pago_monto.error_text = "El abono supera el saldo pendiente"
            page.update()
            return
        
        if db.registrar_pago_prestamo(prestamo_id_pago[0], monto):
            input_pago_monto.value = ""
            bottom_sheet_pago_prestamo.open = False
            actualizar_vista()
            page.show_snack_bar(ft.SnackBar(content=ft.Text(f"Abono registrado: ${monto:,.0f}"), bgcolor=get_colores()["verde"]))
        else:
            input_pago_monto.error_text = "Error al registrar pago"
            page.update()
    
    # Dialogo para agregar ahorro
    bottom_sheet_ahorro = ft.BottomSheet(
        ft.Container(
            ft.Column(
                [
                    ft.Text("🎯 Crear Meta de Ahorro", size=20, weight=ft.FontWeight.BOLD),
                    input_ahorro_nombre,
                    input_ahorro_meta,
                    aporte_inicial_ahorro,
                    origen_ahorro,
                    ft.ElevatedButton("Crear Meta", on_click=guardar_ahorro, width=float("inf"))
                ],
                tight=True,
                spacing=15,
                scroll=ft.ScrollMode.AUTO
            ),
            padding=20,
            border_radius=ft.border_radius.only(top_left=20, top_right=20)
        ),
        is_scroll_controlled=True,
        use_safe_area=True
    )
    
    # Variable para almacenar el ID del ahorro al agregar/retirar monto
    ahorro_id_operacion = [None]
    operacion_tipo = ["agregar"]  # "agregar" o "retirar"
    
    # Dialogo para agregar/retirar monto de ahorro
    bottom_sheet_monto_ahorro = ft.BottomSheet(
        ft.Container(
            ft.Column(
                [
                    ft.Text("💰 Modificar Ahorro", size=20, weight=ft.FontWeight.BOLD),
                    input_monto_ahorro,
                    origen_operacion_ahorro,
                    ft.Text("Elige de dónde sale el aporte o dónde recibir el retiro."),
                    ft.ElevatedButton("Confirmar", on_click=lambda e: confirmar_operacion_ahorro(e), width=float("inf"))
                ],
                tight=True,
                spacing=15,
                scroll=ft.ScrollMode.AUTO
            ),
            padding=20,
            border_radius=ft.border_radius.only(top_left=20, top_right=20)
        ),
        is_scroll_controlled=True,
        use_safe_area=True
    )
    
    def abrir_agregar_monto(id_ahorro):
        cargar_origen_ahorro(origen_operacion_ahorro)
        ahorro_id_operacion[0] = id_ahorro
        operacion_tipo[0] = "agregar"
        input_monto_ahorro.value = ""
        input_monto_ahorro.error_text = None
        input_monto_ahorro.label = "Monto a agregar"
        bottom_sheet_monto_ahorro.open = True
        page.update()
    
    def abrir_retirar_monto(id_ahorro):
        cargar_origen_ahorro(origen_operacion_ahorro)
        ahorro_id_operacion[0] = id_ahorro
        operacion_tipo[0] = "retirar"
        input_monto_ahorro.value = ""
        input_monto_ahorro.error_text = None
        input_monto_ahorro.label = "Monto a retirar"
        bottom_sheet_monto_ahorro.open = True
        page.update()
    
    def confirmar_operacion_ahorro(e):
        input_monto_ahorro.error_text = None
        
        if not input_monto_ahorro.value:
            input_monto_ahorro.error_text = "Requerido"
            page.update()
            return
        
        try:
            monto = float(normalizar_texto_importe(input_monto_ahorro.value))
        except ValueError:
            input_monto_ahorro.error_text = "Debe ser un número"
            page.update()
            return
        
        if monto <= 0:
            input_monto_ahorro.error_text = "Debe ser mayor a 0"
            page.update()
            return

        if not origen_operacion_ahorro.value:
            origen_operacion_ahorro.error_text = "Selecciona efectivo o una cuenta."
            page.update()
            return
        
        exito = db.operar_ahorro_con_origen(
            ahorro_id_operacion[0], monto, cuenta_origen_ahorro(origen_operacion_ahorro), retirar=operacion_tipo[0] == "retirar"
        )
        
        if exito:
            input_monto_ahorro.value = ""
            bottom_sheet_monto_ahorro.open = False
            actualizar_vista()
        else:
            input_monto_ahorro.error_text = "Revisa el saldo disponible y el importe de la meta."
            page.update()
    
    # Dialogo para agregar cuenta bancaria
    bottom_sheet_banco = ft.BottomSheet(
        ft.Container(
            ft.Column(
                [
                    ft.Text("🏦 Agregar Cuenta Bancaria", size=20, weight=ft.FontWeight.BOLD),
                    input_banco_nombre,
                    dropdown_tipo_cuenta,
                    input_banco_saldo,
                    input_banco_limite,
                    ft.Text("ℹ️ El límite solo aplica para tarjetas de crédito", size=11, color="grey600", italic=True),
                    ft.ElevatedButton("Guardar", on_click=guardar_cuenta_bancaria, width=float("inf"))
                ],
                tight=True,
                spacing=12,
                scroll=ft.ScrollMode.AUTO
            ),
            padding=20,
            border_radius=ft.border_radius.only(top_left=20, top_right=20)
        ),
        is_scroll_controlled=True,
        use_safe_area=True
    )
    
    # Variable para almacenar el ID de la cuenta al depositar/retirar
    cuenta_id_operacion = [None]
    operacion_tipo_banco = ["depositar"]  # "depositar" o "retirar"
    
    # Dialogo para depositar/retirar de cuenta bancaria
    bottom_sheet_monto_banco = ft.BottomSheet(
        ft.Container(
            ft.Column(
                [
                    ft.Text("💰 Modificar Saldo", size=20, weight=ft.FontWeight.BOLD),
                    input_monto_banco,
                    ft.ElevatedButton("Confirmar", on_click=lambda e: confirmar_operacion_banco(e), width=float("inf"))
                ],
                tight=True,
                spacing=15,
                scroll=ft.ScrollMode.AUTO
            ),
            padding=20,
            border_radius=ft.border_radius.only(top_left=20, top_right=20)
        ),
        is_scroll_controlled=True,
        use_safe_area=True
    )
    
    def abrir_depositar_banco(id_cuenta):
        cuenta_id_operacion[0] = id_cuenta
        operacion_tipo_banco[0] = "depositar"
        input_monto_banco.value = ""
        input_monto_banco.error_text = None
        input_monto_banco.label = "Monto a depositar"
        bottom_sheet_monto_banco.open = True
        page.update()
    
    def abrir_retirar_banco(id_cuenta):
        cuenta_id_operacion[0] = id_cuenta
        operacion_tipo_banco[0] = "retirar"
        input_monto_banco.value = ""
        input_monto_banco.error_text = None
        input_monto_banco.label = "Monto a retirar"
        bottom_sheet_monto_banco.open = True
        page.update()
    
    def confirmar_operacion_banco(e):
        input_monto_banco.error_text = None
        
        if not input_monto_banco.value:
            input_monto_banco.error_text = "Requerido"
            page.update()
            return
        
        try:
            monto = float(normalizar_texto_importe(input_monto_banco.value))
        except ValueError:
            input_monto_banco.error_text = "Debe ser un número"
            page.update()
            return
        
        if monto <= 0:
            input_monto_banco.error_text = "Debe ser mayor a 0"
            page.update()
            return
        
        exito = False
        if operacion_tipo_banco[0] == "depositar":
            exito = db.agregar_monto_cuenta(cuenta_id_operacion[0], monto)
        else:
            exito = db.retirar_monto_cuenta(cuenta_id_operacion[0], monto)
        
        if exito:
            input_monto_banco.value = ""
            bottom_sheet_monto_banco.open = False
            actualizar_vista()
        else:
            input_monto_banco.error_text = "Error en la operación"
            page.update()

    def abrir_agregar(e):
        nonlocal vista_actual
        
        if vista_actual == "suscripciones":
            # Limpiar campos de suscripción
            input_sub_nombre.value = ""
            input_sub_monto.value = ""
            input_sub_dia.value = ""
            input_sub_nombre.error_text = None
            input_sub_monto.error_text = None
            input_sub_dia.error_text = None
            bottom_sheet_suscripcion.open = True
        elif vista_actual == "prestamos":
            # Limpiar campos de préstamo
            input_prest_banco.value = ""
            input_prest_monto_total.value = ""
            input_prest_cuota.value = ""
            input_prest_dia.value = ""
            input_prest_banco.error_text = None
            input_prest_monto_total.error_text = None
            input_prest_cuota.error_text = None
            input_prest_dia.error_text = None
            bottom_sheet_prestamo.open = True
        elif vista_actual == "por_cobrar":
            abrir_formulario_por_cobrar()
        elif vista_actual == "creditos":
            # Limpiar campos de crédito
            input_credito_desc.value = ""
            input_credito_banco.value = ""
            input_credito_monto.value = ""
            input_credito_meses.value = ""
            input_credito_interes.value = "0"
            input_credito_desc.error_text = None
            input_credito_banco.error_text = None
            input_credito_monto.error_text = None
            input_credito_meses.error_text = None
            input_credito_interes.error_text = None
            bottom_sheet_credito.open = True
        elif vista_actual == "ahorros":
            # Limpiar campos de ahorro
            input_ahorro_nombre.value = ""
            input_ahorro_meta.value = ""
            input_ahorro_nombre.error_text = None
            input_ahorro_meta.error_text = None
            registro_editando[:] = [None, None]
            aporte_inicial_ahorro.value = ""
            aporte_inicial_ahorro.error_text = None
            aporte_inicial_ahorro.visible = True
            origen_ahorro.visible = True
            cargar_origen_ahorro(origen_ahorro)
            bottom_sheet_ahorro.open = True
        elif vista_actual == "bancos":
            # Limpiar campos de cuenta bancaria
            input_banco_nombre.value = ""
            input_banco_saldo.value = "0"
            input_banco_limite.value = "0"
            dropdown_tipo_cuenta.value = "debito"
            input_banco_nombre.error_text = None
            input_banco_saldo.error_text = None
            input_banco_limite.error_text = None
            bottom_sheet_banco.open = True
        else:
            # Limpiar campos de movimiento
            registro_editando[0] = None
            registro_editando[1] = None
            input_desc.value = ""
            input_monto.value = ""
            input_desc.error_text = None
            input_monto.error_text = None
            dropdown_tipo.value = "gasto"
            dropdown_cat.value = "Comida"
            dropdown_destino_movimiento.value = "efectivo"
            cuotas_movimiento.value = "1"
            cuotas_movimiento.error_text = None
            dropdown_banco_movimiento.visible = False
            actualizar_opciones_destino()
            bottom_sheet_movimiento.open = True
        
        page.update()

    # =====================================================
    # FUNCIONES DE EDICIÓN
    # =====================================================
    
    def abrir_editar_movimiento(mov):
        """Abre el formulario para editar un movimiento"""
        if len(mov) >= 7:
            id_mov, tipo, cat, monto, desc, fecha, modo = mov[:7]
        else:
            id_mov, tipo, cat, monto, desc, fecha = mov
        
        registro_editando[0] = "movimiento"
        registro_editando[1] = id_mov
        
        input_desc.value = desc
        input_monto.value = formatear_texto_importe(monto)
        dropdown_tipo.value = tipo
        dropdown_cat.value = cat
        detalle = db.obtener_movimiento_edicion(id_mov)
        if detalle and detalle[2] is not None:
            page.show_snack_bar(ft.SnackBar(content=ft.Text("Las compras con tarjeta se eliminan desde Créditos; aquí solo se editan movimientos de efectivo o banco."), bgcolor=colores["naranja"]))
            registro_editando[0] = None
            return
        medio_pago, cuenta_id = detalle[:2] if detalle else ("efectivo", None)
        dropdown_destino_movimiento.value = "banco" if medio_pago == "banco" else "efectivo"
        actualizar_opciones_destino()
        if cuenta_id is not None:
            dropdown_banco_movimiento.value = f"cuenta_{cuenta_id}"

        bottom_sheet_movimiento.open = True
        page.update()
    
    def abrir_editar_suscripcion(sub):
        """Abre el formulario para editar una suscripción"""
        id_sub, nombre, monto, dia_cobro, activa = sub
        
        registro_editando[0] = "suscripcion"
        registro_editando[1] = id_sub
        
        input_sub_nombre.value = nombre
        input_sub_monto.value = formatear_texto_importe(monto)
        input_sub_dia.value = str(dia_cobro)
        
        bottom_sheet_suscripcion.open = True
        page.update()
    
    def abrir_editar_prestamo(pres):
        """Abre el formulario para editar un préstamo"""
        id_pres, banco, monto_total, monto_pagado, cuota_mensual, dia_pago, fecha_inicio, activo = pres
        
        registro_editando[0] = "prestamo"
        registro_editando[1] = id_pres
        
        input_prest_banco.value = banco
        input_prest_monto_total.value = formatear_texto_importe(monto_total)
        input_prest_cuota.value = formatear_texto_importe(cuota_mensual)
        input_prest_dia.value = str(dia_pago)
        
        bottom_sheet_prestamo.open = True
        page.update()
    
    def abrir_editar_ahorro(aho):
        """Abre el formulario para editar un ahorro"""
        id_aho, nombre, meta, monto_actual, fecha_inicio, completado = aho
        
        registro_editando[0] = "ahorro"
        registro_editando[1] = id_aho
        
        input_ahorro_nombre.value = nombre
        input_ahorro_meta.value = formatear_texto_importe(meta)
        aporte_inicial_ahorro.visible = False
        origen_ahorro.visible = False
        
        bottom_sheet_ahorro.open = True
        page.update()
    
    # =====================================================
    # VISTA DE CONFIGURACIÓN
    # =====================================================
    
    def crear_vista_configuracion():
        """Crea la vista de configuración"""
        colores = get_colores()
        tema_actual = db.obtener_tema()
        es_oscuro = tema_actual == "dark"
        
        def cambiar_tema(e):
            nuevo_tema = "dark" if e.control.value else "light"
            db.guardar_tema(nuevo_tema)
            page.theme_mode = ft.ThemeMode.DARK if nuevo_tema == "dark" else ft.ThemeMode.LIGHT
            colores_actuales = get_colores()
            page.bgcolor = colores_actuales["fondo"]
            page.appbar.bgcolor = colores_actuales["appbar"]
            page.navigation_bar.bgcolor = colores_actuales["tarjeta"]
            page.floating_action_button.bgcolor = colores_actuales["azul"]
            page.floating_action_button.foreground_color = "white"
            for campo in campos_texto_app:
                campo.color = colores_actuales["texto"]
                campo.bgcolor = colores_actuales["input_bg"]
                campo.border_color = colores_actuales["input_border"]
            for campo_pin in pin_inputs:
                campo_pin.color = colores_actuales["texto"]
                campo_pin.bgcolor = colores_actuales["tarjeta"]
                campo_pin.border_color = colores_actuales["borde"]
                campo_pin.focused_border_color = colores_actuales["azul"]
            for campo_pin in (input_pin_actual_cambio, input_pin_nuevo_cambio, input_respuesta_cambio_pin):
                campo_pin.color = colores_actuales["texto"]
                campo_pin.bgcolor = colores_actuales["input_bg"]
                campo_pin.border_color = colores_actuales["input_border"]
                campo_pin.focused_border_color = colores_actuales["azul"]
            dropdown_pregunta_cambio_pin.color = colores_actuales["texto"]
            dropdown_pregunta_cambio_pin.bgcolor = colores_actuales["input_bg"]
            dropdown_pregunta_cambio_pin.border_color = colores_actuales["input_border"]
            aplicar_texto_blanco_modo_oscuro()
            page.update()
            actualizar_vista()
        
        def cambiar_pin(e):
            """Solicita PIN actual y PIN nuevo sin sacar al usuario de la app."""
            colores_pin = get_colores()
            input_pin_actual_cambio.value = ""
            input_pin_nuevo_cambio.value = ""
            input_pin_actual_cambio.error_text = None
            input_pin_nuevo_cambio.error_text = None
            for campo_pin in (input_pin_actual_cambio, input_pin_nuevo_cambio, input_respuesta_cambio_pin):
                campo_pin.color = colores_pin["texto"]
                campo_pin.bgcolor = colores_pin["input_bg"]
                campo_pin.border_color = colores_pin["input_border"]
                campo_pin.focused_border_color = colores_pin["azul"]
            dropdown_pregunta_cambio_pin.color = colores_pin["texto"]
            dropdown_pregunta_cambio_pin.bgcolor = colores_pin["input_bg"]
            dropdown_pregunta_cambio_pin.border_color = colores_pin["input_border"]
            bottom_sheet_cambiar_pin.content.bgcolor = colores_pin["tarjeta"]
            bottom_sheet_cambiar_pin.content.content.controls[0].color = colores_pin["texto"]
            bottom_sheet_cambiar_pin.open = True
            page.update()
        
        def exportar_backup(e):
            """Exporta todos los datos"""
            try:
                datos = db.exportar_datos()
                if datos:
                    if es_android():
                        page.set_clipboard(datos)
                        page.show_snack_bar(ft.SnackBar(
                            content=ft.Text("Respaldo JSON copiado. Pégalo en una nota o archivo .json y guárdalo fuera del teléfono."),
                            bgcolor=colores["verde"], duration=7000,
                        ))
                        return
                    nombre_archivo = f"JFinanzas_backup_{datetime.datetime.now().strftime('%Y%m%d_%H%M%S')}.json"
                    json_respaldo_pendiente[0] = datos
                    json_picker.save_file(file_name=nombre_archivo, dialog_title="Guardar respaldo JSON", allowed_extensions=["json"])
                else:
                    page.show_snack_bar(
                        ft.SnackBar(content=ft.Text("❌ Error al exportar"), bgcolor=colores["rojo"])
                    )
            except Exception as ex:
                page.show_snack_bar(
                    ft.SnackBar(content=ft.Text(f"❌ Error: {ex}"), bgcolor=colores["rojo"])
                )

        def copiar_backup_json(e):
            try:
                datos = db.exportar_datos()
                if not datos:
                    raise ValueError("No se pudieron leer los datos para el respaldo.")
                page.set_clipboard(datos)
                page.show_snack_bar(ft.SnackBar(
                    content=ft.Text("✅ Respaldo JSON copiado. Pégalo en una nota o archivo .json para conservarlo."),
                    bgcolor=colores["verde"], duration=6000,
                ))
            except Exception as ex:
                page.show_snack_bar(ft.SnackBar(
                    content=ft.Text(f"No se pudo copiar el respaldo: {ex}"), bgcolor=colores["rojo"]
                ))

        pdf_respaldo_pendiente = [None]
        json_respaldo_pendiente = [None]

        def guardar_json_respaldo(e: ft.FilePickerResultEvent):
            if not e.path or json_respaldo_pendiente[0] is None:
                return
            try:
                with open(e.path, "w", encoding="utf-8") as archivo:
                    archivo.write(json_respaldo_pendiente[0])
                page.show_snack_bar(ft.SnackBar(content=ft.Text("✅ Respaldo JSON guardado."), bgcolor=colores["verde"]))
            except Exception as ex:
                page.show_snack_bar(ft.SnackBar(content=ft.Text(f"❌ No se pudo guardar el respaldo: {ex}"), bgcolor=colores["rojo"]))

        json_picker = ft.FilePicker(on_result=guardar_json_respaldo)
        page.overlay.append(json_picker)

        def guardar_pdf_respaldo(e: ft.FilePickerResultEvent):
            if not e.path or pdf_respaldo_pendiente[0] is None:
                return
            try:
                with open(e.path, "wb") as archivo:
                    archivo.write(pdf_respaldo_pendiente[0])
                page.show_snack_bar(ft.SnackBar(
                    content=ft.Text("✅ PDF guardado. Desde el archivo puedes compartirlo por WhatsApp, correo, Drive u otra aplicación."),
                    bgcolor=colores["verde"], duration=6000
                ))
            except Exception as ex:
                page.show_snack_bar(ft.SnackBar(content=ft.Text(f"❌ No se pudo guardar el PDF: {ex}"), bgcolor=colores["rojo"]))

        pdf_picker = ft.FilePicker(on_result=guardar_pdf_respaldo)
        page.overlay.append(pdf_picker)

        def exportar_backup_pdf(e):
            try:
                datos = db.exportar_datos()
                if not datos:
                    raise ValueError("No se pudieron leer los datos para el respaldo.")
                pdf_respaldo_pendiente[0] = crear_pdf_respaldo(datos)
                nombre = f"JFinanzas_respaldo_{datetime.datetime.now():%Y%m%d_%H%M%S}.pdf"
                pdf_picker.save_file(file_name=nombre, dialog_title="Guardar respaldo PDF", allowed_extensions=["pdf"])
            except Exception as ex:
                page.show_snack_bar(ft.SnackBar(content=ft.Text(f"❌ Error al crear el PDF: {ex}"), bgcolor=colores["rojo"]))
        
        # FilePicker para importar backup
        def resultado_file_picker(e: ft.FilePickerResultEvent):
            if e.files and len(e.files) > 0:
                archivo = e.files[0]
                try:
                    contenido = getattr(archivo, "bytes", None)
                    if contenido is not None:
                        json_data = contenido.decode("utf-8-sig") if isinstance(contenido, bytes) else str(contenido)
                    elif archivo.path:
                        with open(archivo.path, "r", encoding="utf-8-sig") as f:
                            json_data = f.read()
                    else:
                        raise ValueError("El selector no entregó acceso al archivo. Intenta elegir el JSON nuevamente.")
                    
                    pedir_confirmacion_restauracion(json_data)
                except Exception as ex:
                    page.show_snack_bar(
                        ft.SnackBar(content=ft.Text(f"❌ Error: {ex}"), bgcolor=colores["rojo"])
                    )
        
        file_picker = ft.FilePicker(on_result=resultado_file_picker)
        page.overlay.append(file_picker)
        
        def importar_backup(e):
            """Abre el selector de archivos para importar"""
            file_picker.pick_files(
                    allowed_extensions=["json"],
                    dialog_title="Selecciona el archivo de backup",
                    file_type=ft.FilePickerFileType.CUSTOM,
                    with_data=True,
                )
        
        return ft.Column([
            ft.Container(
                content=ft.Column([
                    ft.Text("⚙️ Configuración", size=24, weight=ft.FontWeight.BOLD, color=colores["texto"]),
                    ft.Divider(height=20, color=colores["borde"]),
                    
                    # Tema
                    ft.Container(
                        content=ft.Row([
                            ft.Icon("dark_mode", color=colores["purple"]),
                            ft.Column([
                                ft.Text("Modo Oscuro", weight=ft.FontWeight.BOLD, color=colores["texto"]),
                                ft.Text("Cambia la apariencia de la app", size=12, color=colores["texto_secundario"]),
                            ], expand=True, spacing=2),
                            ft.Switch(value=es_oscuro, on_change=cambiar_tema)
                        ]),
                        padding=15,
                        bgcolor=colores["purple_bg"],
                        border_radius=10,
                    ),
                    ft.Container(
                        content=ft.Row([
                            ft.Icon("picture_as_pdf", color=colores["rojo"]),
                            ft.Column([
                                ft.Text("Exportar respaldo PDF", weight=ft.FontWeight.BOLD, color=colores["texto"]),
                                ft.Text("Guarda una copia legible para compartir", size=12, color=colores["texto_secundario"]),
                            ], expand=True, spacing=2),
                            ft.IconButton(icon="share", on_click=exportar_backup_pdf, icon_color=colores["texto"])
                        ]),
                        padding=15,
                        bgcolor=colores["rojo_bg"],
                        border_radius=10,
                    ),
                    ft.Divider(height=10, color="transparent"),
                    
                    # Seguridad
                    ft.Container(
                        content=ft.Row([
                            ft.Icon("lock", color=colores["azul"]),
                            ft.Column([
                                ft.Text("Cambiar PIN", weight=ft.FontWeight.BOLD, color=colores["texto"]),
                                ft.Text("Modifica tu PIN de acceso", size=12, color=colores["texto_secundario"]),
                            ], expand=True, spacing=2),
                            ft.IconButton(icon="chevron_right", on_click=cambiar_pin, icon_color=colores["texto"])
                        ]),
                        padding=15,
                        bgcolor=colores["azul_bg"],
                        border_radius=10,
                    ),
                    ft.Divider(height=10, color="transparent"),
                    
                    # Backup - Exportar
                    ft.Container(
                        content=ft.Row([
                            ft.Icon("backup", color=colores["verde"]),
                            ft.Column([
                                ft.Text("Exportar Backup", weight=ft.FontWeight.BOLD, color=colores["texto"]),
                                ft.Text("Guárdalo fuera del teléfono para reinstalar o recuperar el PIN", size=12, color=colores["texto_secundario"]),
                            ], expand=True, spacing=2),
                            ft.IconButton(icon="content_copy", tooltip="Copiar respaldo JSON", on_click=copiar_backup_json, icon_color=colores["texto"]),
                            ft.IconButton(icon="download", tooltip="Guardar respaldo JSON", on_click=exportar_backup, icon_color=colores["texto"])
                        ]),
                        padding=15,
                        bgcolor=colores["verde_bg"],
                        border_radius=10,
                    ),
                    ft.Divider(height=10, color="transparent"),
                    
                    # Backup - Importar
                    ft.Container(
                        content=ft.Row([
                            ft.Icon("cloud_upload", color=colores["cyan"]),
                            ft.Column([
                                ft.Text("Importar Backup", weight=ft.FontWeight.BOLD, color=colores["texto"]),
                                ft.Text("Restaura desde un archivo o pega un respaldo JSON", size=12, color=colores["texto_secundario"]),
                            ], expand=True, spacing=2),
                            ft.IconButton(icon="upload_file", tooltip="Seleccionar archivo", on_click=importar_backup, icon_color=colores["texto"]),
                            ft.IconButton(icon="content_paste", tooltip="Pegar respaldo JSON", on_click=abrir_restauracion_pegada, icon_color=colores["texto"]),
                        ]),
                        padding=15,
                        bgcolor=colores["cyan_bg"],
                        border_radius=10,
                    ),
                    ft.Divider(height=20, color="transparent"),
                    
                    # Info de la app
                    ft.Container(
                        content=ft.Column([
                            ft.Text("📱 Mis Finanzas", size=18, weight=ft.FontWeight.BOLD, color=colores["texto"]),
                            ft.Text("Versión 2.0", size=14, color=colores["texto_secundario"]),
                            ft.Text("Gestiona tus finanzas de forma inteligente", size=12, color=colores["texto_secundario"]),
                            ft.Divider(height=10, color="transparent"),
                            ft.Row([
                                ft.Icon("code", size=16, color=colores["texto_secundario"]),
                                ft.Text("Desarrollado con Flet + Python", size=11, color=colores["texto_secundario"]),
                            ], spacing=5)
                        ], horizontal_alignment=ft.CrossAxisAlignment.CENTER),
                        padding=20,
                        bgcolor=colores["gris_bg"],
                        border_radius=15,
                        alignment=ft.alignment.center
                    ),
                ]),
                padding=20,
                expand=True
            )
        ], spacing=0, expand=True, scroll=ft.ScrollMode.AUTO)
    
    # =====================================================
    # VISTA DE PRESUPUESTOS
    # =====================================================
    
    def crear_vista_presupuestos():
        """Crea controles de gasto por categoría y permite agregar controles personalizados."""
        colores = get_colores()
        lista_presupuestos = ft.ListView(spacing=10, padding=10, expand=True)
        presupuestos = db.obtener_presupuestos()

        if not presupuestos:
            categorias = ["Comida"]
        else:
            categorias = sorted({registro[1] for registro in presupuestos})
        gastos_del_mes = db.obtener_gastos_por_categoria_mes()

        def abrir_agregar_control(e):
            selector_tipo = ft.Dropdown(
                label="Tipo de gasto",
                options=[ft.dropdown.Option(c) for c in ("Comida", "Transporte", "Servicios", "Ocio", "Salud", "Compras", "Educación", "Otro")],
                value="Otro",
            )
            nombre = ft.TextField(label="Nombre del control", hint_text="Ej.: Mascotas, arriendo, bencina")

            def guardar_control(_):
                etiqueta = (nombre.value or "").strip()
                if not etiqueta:
                    nombre.error_text = "Escribe un nombre para este control."
                    page.update()
                    return
                categoria = f"{selector_tipo.value} · {etiqueta}"
                if any(registro[1] == categoria for registro in db.obtener_presupuestos()):
                    nombre.error_text = "Ya existe un control con ese tipo y nombre."
                    page.update()
                    return
                if db.agregar_categoria_personalizada(categoria, "gasto") and db.agregar_presupuesto(categoria, 0):
                    hoja.open = False
                    if hoja in page.overlay:
                        page.overlay.remove(hoja)
                    page.update()
                    actualizar_vista()
                    page.show_snack_bar(ft.SnackBar(
                        content=ft.Text(f"Control ‘{categoria}’ agregado. Define su límite mensual."),
                        bgcolor=colores["verde"], duration=5000,
                    ))
                else:
                    nombre.error_text = "No se pudo crear el control. Prueba con otro nombre."
                    page.update()

            def cerrar_hoja(_):
                hoja.open = False
                if hoja in page.overlay:
                    page.overlay.remove(hoja)
                page.update()

            hoja = ft.BottomSheet(
                ft.Container(
                    content=ft.Column([
                        ft.Text("➕ Nuevo control de gasto", size=20, weight=ft.FontWeight.BOLD, color=colores["texto"]),
                        selector_tipo,
                        nombre,
                        ft.Row([
                            ft.TextButton("Cancelar", on_click=cerrar_hoja),
                            ft.ElevatedButton("Agregar", on_click=guardar_control, bgcolor=colores["verde"], color="white"),
                        ], alignment=ft.MainAxisAlignment.END),
                    ], tight=True, spacing=12),
                    padding=20, bgcolor=colores["tarjeta"],
                    border_radius=ft.border_radius.only(top_left=20, top_right=20),
                ),
                is_scroll_controlled=True, use_safe_area=True,
            )
            page.overlay.append(hoja)
            hoja.open = True
            aplicar_texto_blanco_modo_oscuro()
            page.update()
        
        # Header
        header = ft.Container(
            content=ft.Column([
                ft.Row([
                    ft.Text("📋 Control de gastos", size=20, weight=ft.FontWeight.BOLD, color=colores["texto"], expand=True),
                    ft.ElevatedButton("Agregar", icon="add", on_click=abrir_agregar_control,
                                      bgcolor=colores["verde"], color="white"),
                ], alignment=ft.MainAxisAlignment.SPACE_BETWEEN),
                ft.Text("Define un límite mensual por tipo de gasto. Puedes crear controles con el nombre que quieras.",
                        size=14, color=colores["texto_secundario"]),
            ], spacing=10),
            padding=20,
            bgcolor=colores["naranja_bg"],
            border_radius=15,
            margin=10
        )
        
        for cat in categorias:
            # Buscar si hay presupuesto definido
            presupuesto_cat = next((p for p in presupuestos if p[1] == cat), None)
            limite = presupuesto_cat[2] if presupuesto_cat else 0
            id_pres = presupuesto_cat[0] if presupuesto_cat else None
            
            gasto_actual = gastos_del_mes.get(cat, 0)
            porcentaje = (gasto_actual / limite * 100) if limite > 0 else 0
            
            # Color según el porcentaje
            if porcentaje >= 100:
                color_progreso = colores["rojo"]
                estado = "⚠️ Excedido"
            elif porcentaje >= 80:
                color_progreso = colores["naranja"]
                estado = "⚡ Cerca del límite"
            else:
                color_progreso = colores["verde"]
                estado = "✅ Dentro del presupuesto"
            
            campo_limite = ft.TextField(
                hint_text="Límite",
                value=formatear_texto_importe(limite) if limite > 0 else "",
                keyboard_type=ft.KeyboardType.NUMBER,
                width=120,
                height=40,
                text_size=14,
                data=cat,
                on_change=formatear_campo_importe,
            )

            item = ft.Container(
                content=ft.Column([
                    ft.Row([
                        ft.Text(cat, weight=ft.FontWeight.BOLD, size=15, color=colores["texto"]),
                        ft.Text(estado if limite > 0 else "Sin límite", size=12, 
                               color=color_progreso if limite > 0 else colores["texto_secundario"]),
                    ], alignment=ft.MainAxisAlignment.SPACE_BETWEEN),
                    ft.Row([
                        ft.Text(f"Gastado: ${gasto_actual:,.0f}", size=13, color=colores["texto"]),
                        ft.Text(f"Límite: ${limite:,.0f}" if limite > 0 else "No definido", 
                               size=13, color=colores["texto_secundario"]),
                    ], alignment=ft.MainAxisAlignment.SPACE_BETWEEN),
                    ft.ProgressBar(
                        value=min(porcentaje/100, 1) if limite > 0 else 0,
                        color=color_progreso,
                        bgcolor=colores["borde"]
                    ) if limite > 0 else ft.Container(),
                    ft.Row([
                        campo_limite,
                        ft.ElevatedButton(
                            "Guardar",
                            bgcolor=colores["naranja"],
                            color="white",
                            height=40,
                            on_click=lambda e, c=cat, campo=campo_limite: guardar_presupuesto_cat(e, c, campo)
                        ),
                        ft.IconButton(
                            icon="delete",
                            icon_color=colores["rojo"],
                            tooltip="Eliminar límite",
                            on_click=lambda e, i=id_pres, c=cat: confirmar_borrado("presupuesto", i, f"presupuesto de {c}") if i else None,
                            visible=limite > 0
                        )
                    ], spacing=10)
                ], spacing=8),
                padding=15,
                bgcolor=colores["tarjeta"],
                border_radius=12,
                border=ft.border.all(1, colores["borde"])
            )
            lista_presupuestos.controls.append(item)
        
        return ft.Column([header, lista_presupuestos], spacing=0, expand=True)
    
    def guardar_presupuesto_cat(e, categoria, campo):
        """Guarda el límite usando la referencia directa al campo del formulario."""
        texto_limite = normalizar_texto_importe(campo.value)
        try:
            limite = float(texto_limite)
        except (TypeError, ValueError):
            campo.error_text = "Ingresa un monto válido."
            campo.update()
            return

        if limite <= 0:
            campo.error_text = "El límite debe ser mayor que cero."
            campo.update()
            return

        campo.error_text = None
        if not db.agregar_presupuesto(categoria, limite):
            page.show_snack_bar(ft.SnackBar(
                content=ft.Text("No se pudo guardar el límite. Inténtalo nuevamente."), bgcolor="red"
            ))
            return

        # Actualizar el resumen y reconstruir la vista deja navegación y lista en
        # un estado fresco después de guardar, también al volver desde otra sección.
        actualizar_vista()
        page.show_snack_bar(ft.SnackBar(
            content=ft.Text(f"✅ Límite de {categoria} guardado"), bgcolor="green"
        ))
    
    # =====================================================
    # VISTA DE TRANSFERENCIAS
    # =====================================================
    
    def crear_vista_transferencias():
        """Crea la vista de transferencias entre cuentas"""
        colores = get_colores()
        cuentas = db.obtener_cuentas_bancarias()
        
        # Header con formulario de transferencia
        cuentas_transferibles = [
            c for c in cuentas
            if "credito" not in str(c[2] or "").strip().casefold().replace("é", "e")
            and "credit" not in str(c[2] or "").strip().casefold()
        ]
        opciones_cuentas = [ft.dropdown.Option(str(c[0]), f"{c[1]} ({c[2]})") for c in cuentas_transferibles]
        
        dropdown_origen = ft.Dropdown(
            label="Cuenta origen",
            options=opciones_cuentas,
            width=150
        )
        
        dropdown_destino = ft.Dropdown(
            label="Cuenta destino",
            options=opciones_cuentas,
            width=150
        )
        
        input_monto_trans = ft.TextField(
            label="Monto",
            keyboard_type=ft.KeyboardType.NUMBER,
            width=120,
            color=colores["texto"],
            bgcolor=colores["input_bg"],
            border_color=colores["input_border"],
            on_change=formatear_campo_importe,
        )
        
        def realizar_transferencia_click(e):
            if not dropdown_origen.value or not dropdown_destino.value or not input_monto_trans.value:
                page.show_snack_bar(
                    ft.SnackBar(content=ft.Text("❌ Completa todos los campos"), bgcolor=colores["rojo"])
                )
                return
            
            if dropdown_origen.value == dropdown_destino.value:
                page.show_snack_bar(
                    ft.SnackBar(content=ft.Text("❌ Las cuentas deben ser diferentes"), bgcolor=colores["rojo"])
                )
                return
            
            try:
                monto = float(normalizar_texto_importe(input_monto_trans.value))
                if monto <= 0:
                    raise ValueError()
                cuenta_origen_id = int(dropdown_origen.value)
                cuenta_destino_id = int(dropdown_destino.value)
                nombre_origen = next((c[1] for c in cuentas_transferibles if c[0] == cuenta_origen_id), "origen")
                nombre_destino = next((c[1] for c in cuentas_transferibles if c[0] == cuenta_destino_id), "destino")
            except (TypeError, ValueError):
                page.show_snack_bar(
                    ft.SnackBar(content=ft.Text("❌ Monto inválido"), bgcolor=colores["rojo"])
                )
                return

            if not db.realizar_transferencia(cuenta_origen_id, cuenta_destino_id, monto):
                page.show_snack_bar(ft.SnackBar(
                    content=ft.Text("❌ No se realizó: revisa que ambas cuentas estén activas y no sean tarjetas de crédito."),
                    bgcolor=colores["rojo"], duration=6000,
                ))
                return

            ultima_transferencia[0] = (
                monto, nombre_origen, nombre_destino,
                datetime.datetime.now().strftime("%Y-%m-%d %H:%M"),
            )
            dropdown_origen.value = None
            dropdown_destino.value = None
            input_monto_trans.value = ""
            try:
                refrescar_historial_transferencias(ultima_transferencia[0])
                actualizar_balance()
                page.update()
            except Exception:
                # El registro ya quedó confirmado en SQLite; reconstruye la vista
                # sin reportar falsamente que el problema fue el monto.
                actualizar_vista()
            page.show_snack_bar(ft.SnackBar(
                content=ft.Text(f"✅ Transferencia guardada: ${monto:,.0f} · {nombre_origen} → {nombre_destino}"),
                bgcolor=colores["verde"], duration=7000,
            ))
        
        header = ft.Container(
            content=ft.Column([
                ft.Text("🔄 Transferir entre Cuentas", size=20, weight=ft.FontWeight.BOLD, color=colores["texto"]),
                ft.Divider(height=10, color="transparent"),
                ft.Row([dropdown_origen, ft.Icon("arrow_forward", color=colores["texto"]), dropdown_destino], 
                       alignment=ft.MainAxisAlignment.CENTER, spacing=10),
                ft.Row([
                    input_monto_trans,
                    ft.ElevatedButton("Transferir", icon="send", bgcolor=colores["cyan"], color="white",
                                     on_click=realizar_transferencia_click)
                ], alignment=ft.MainAxisAlignment.CENTER, spacing=10)
            ], horizontal_alignment=ft.CrossAxisAlignment.CENTER),
            padding=20,
            bgcolor=colores["cyan_bg"],
            border_radius=15,
            margin=10
        )
        
        # Historial de transferencias
        lista_trans = ft.ListView(spacing=10, padding=10, expand=True)

        def crear_tarjeta_transferencia(trans):
            _id, origen, destino, monto, fecha, _descripcion = trans
            return ft.Container(
                content=ft.Row([
                    ft.Icon("swap_horiz", color=colores["cyan"]),
                    ft.Column([
                        ft.Text(f"{origen} → {destino}", weight=ft.FontWeight.BOLD, size=14, color=colores["texto"]),
                        ft.Text(fecha, size=12, color=colores["texto_secundario"]),
                    ], expand=True, spacing=2),
                    ft.Text(f"${monto:,.0f}", weight=ft.FontWeight.BOLD, color=colores["cyan"], size=16)
                ]),
                padding=12, bgcolor=colores["tarjeta"], border_radius=10,
                border=ft.border.all(1, colores["borde"]),
            )

        def refrescar_historial_transferencias(confirmacion=None):
            """Repinta el historial tras confirmar el commit, sin navegar fuera y volver."""
            lista_trans.controls.clear()
            if confirmacion:
                monto_ok, origen_ok, destino_ok, fecha_ok = confirmacion
                lista_trans.controls.append(ft.Container(
                    content=ft.Row([
                        ft.Icon("check_circle", color=colores["verde"], size=26),
                        ft.Column([
                            ft.Text("Transferencia guardada", weight=ft.FontWeight.BOLD, color=colores["verde"]),
                            ft.Text(f"${monto_ok:,.0f} · {origen_ok} → {destino_ok} · {fecha_ok}", color=colores["texto"]),
                        ], spacing=3, expand=True),
                    ]), padding=14, bgcolor=colores["tarjeta"],
                    border=ft.border.all(1, colores["verde"]), border_radius=12,
                ))
            filas = db.obtener_transferencias()
            if not filas:
                lista_trans.controls.append(ft.Container(
                    content=ft.Text("No hay transferencias registradas.", italic=True, color=colores["texto_secundario"]),
                    padding=40, alignment=ft.alignment.center,
                ))
            else:
                lista_trans.controls.extend(crear_tarjeta_transferencia(fila) for fila in filas)

        confirmacion_transferencia = None
        if ultima_transferencia[0]:
            monto_ok, origen_ok, destino_ok, fecha_ok = ultima_transferencia[0]
            confirmacion_transferencia = ft.Container(
                content=ft.Row([
                    ft.Icon("check_circle", color=colores["verde"], size=28),
                    ft.Column([
                        ft.Text("Transferencia realizada", weight=ft.FontWeight.BOLD, color=colores["verde"]),
                        ft.Text(f"${monto_ok:,.0f} · {origen_ok} → {destino_ok} · {fecha_ok}", color=colores["texto"]),
                    ], spacing=3, expand=True),
                ]),
                padding=14, margin=ft.padding.symmetric(horizontal=12, vertical=4),
                bgcolor=colores["tarjeta"], border=ft.border.all(1, colores["verde"]), border_radius=12,
            )
        
        refrescar_historial_transferencias()
        
        return ft.Column([
            header,
            *([confirmacion_transferencia] if confirmacion_transferencia else []),
            ft.Container(
                content=ft.Text("📜 Historial de Transferencias", size=16, weight=ft.FontWeight.BOLD, color=colores["texto"]),
                padding=ft.padding.only(left=15, top=10)
            ),
            lista_trans
        ], spacing=0, expand=True)
    
    def navegar_a(seccion):
        nonlocal vista_actual
        vista_actual = seccion
        actualizar_vista()
    
    def mostrar_menu_mas():
        """Muestra el menú con opciones adicionales"""
        def ir_a_seccion(seccion):
            nonlocal vista_actual
            vista_actual = seccion
            bottom_sheet_mas.open = False
            page.update()
            actualizar_vista()
        
        opciones_mas = [
            {"icono": "subscriptions", "titulo": "Suscripciones", "subtitulo": "Netflix, Spotify, etc.", "seccion": "suscripciones", "color": colores["naranja"]},
            {"icono": "account_balance", "titulo": "Préstamos", "subtitulo": "Deudas bancarias", "seccion": "prestamos", "color": colores["purple"]},
            {"icono": "credit_card", "titulo": "Créditos", "subtitulo": "Compras a meses", "seccion": "creditos", "color": colores["indigo"]},
            {"icono": "account_balance_wallet", "titulo": "Cuentas Bancarias", "subtitulo": "Administra tus cuentas", "seccion": "bancos", "color": colores["cyan"]},
            {"icono": "swap_horiz", "titulo": "Transferencias", "subtitulo": "Entre cuentas", "seccion": "transferencias", "color": colores["teal"]},
        ]
        
        lista_opciones = []
        for op in opciones_mas:
            lista_opciones.append(
                ft.ListTile(
                    leading=ft.Container(
                        content=ft.Icon(op["icono"], color="white", size=24),
                        width=45,
                        height=45,
                        border_radius=12,
                        bgcolor=op["color"],
                        alignment=ft.alignment.center
                    ),
                    title=ft.Text(op["titulo"], weight=ft.FontWeight.W_500, color=colores["texto"]),
                    subtitle=ft.Text(op["subtitulo"], size=12, color=colores["texto_secundario"]),
                    on_click=lambda e, s=op["seccion"]: ir_a_seccion(s),
                )
            )
            lista_opciones.append(ft.Divider(height=1, color=colores["borde"]))
        
        bottom_sheet_mas.content = ft.Container(
            content=ft.Column([
                ft.Container(
                    content=ft.Row([
                        ft.Text("Más opciones", size=18, weight=ft.FontWeight.BOLD, color=colores["texto"]),
                        ft.IconButton(
                            icon="close",
                            icon_color=colores["texto_secundario"],
                            on_click=lambda e: cerrar_menu_mas()
                        )
                    ], alignment=ft.MainAxisAlignment.SPACE_BETWEEN),
                    padding=ft.padding.only(left=20, right=10, top=10)
                ),
                ft.Divider(height=1, color=colores["borde"]),
                ft.Column(lista_opciones, spacing=0),
            ], spacing=0, tight=True),
            bgcolor=colores["tarjeta"],
            border_radius=ft.border_radius.only(top_left=20, top_right=20),
        )
        bottom_sheet_mas.open = True
        page.update()
    
    def cerrar_menu_mas():
        bottom_sheet_mas.open = False
        page.update()
    
    # Bottom sheet para menú "Más"
    bottom_sheet_mas = ft.BottomSheet(
        content=ft.Container(height=100),
        open=False,
    )

    botones_navegacion = {}
    
    def actualizar_vista():
        """Actualiza la vista actual"""
        nonlocal vista_actual
        
        actualizar_balance()
        contenedor_principal.controls.clear()
        
        if vista_actual == "inicio":
            contenedor_principal.controls.append(crear_vista_inicio())
        elif vista_actual == "suscripciones":
            contenedor_principal.controls.append(crear_vista_suscripciones())
        elif vista_actual == "prestamos":
            contenedor_principal.controls.append(crear_vista_prestamos())
        elif vista_actual == "por_cobrar":
            contenedor_principal.controls.append(crear_vista_por_cobrar())
        elif vista_actual == "creditos":
            contenedor_principal.controls.append(crear_vista_creditos())
        elif vista_actual == "ahorros":
            contenedor_principal.controls.append(crear_vista_ahorros())
        elif vista_actual == "bancos":
            contenedor_principal.controls.append(crear_vista_bancos())
        elif vista_actual == "balance":
            contenedor_principal.controls.append(crear_vista_balance_mensual())
        elif vista_actual == "presupuestos":
            contenedor_principal.controls.append(crear_vista_presupuestos())
        elif vista_actual == "transferencias":
            contenedor_principal.controls.append(crear_vista_transferencias())
        elif vista_actual == "configuracion":
            contenedor_principal.controls.append(crear_vista_configuracion())

        colores_actuales = get_colores()
        page.appbar.bgcolor = colores_actuales["appbar"]
        page.navigation_bar.bgcolor = colores_actuales["tarjeta"]
        for seccion, boton in botones_navegacion.items():
            seleccionado = vista_actual == seccion
            boton.bgcolor = colores_actuales["azul_bg"] if seleccionado else "transparent"
            boton.icon_color = colores_actuales["azul"] if seleccionado else colores_actuales["texto_secundario"]
        page.floating_action_button.visible = (
            app_desbloqueada[0]
            and not contenedor_onboarding.visible
            and vista_actual not in ("balance", "configuracion", "presupuestos")
        )
        page.floating_action_button.bgcolor = colores_actuales["azul"]
        page.floating_action_button.foreground_color = "white"
        page.navigation_bar.visible = app_desbloqueada[0] and not contenedor_onboarding.visible

        aplicar_texto_blanco_modo_oscuro()
        page.update()

    # Barra superior con botón de configuración
    page.appbar = ft.AppBar(
        title=ft.Text("💰 Mis Finanzas", color="white", size=20),
        center_title=True,
        bgcolor=colores["appbar"],
        elevation=2,
        actions=[
            ft.IconButton(
                icon="settings",
                icon_color="white",
                tooltip="Configuración",
                on_click=lambda e: ir_a_configuracion()
            )
        ]
    )
    
    def ir_a_configuracion():
        nonlocal vista_actual
        vista_actual = "configuracion"
        actualizar_vista()

    # Barra de navegación desplazable: solo iconos, sin botón de "Más".
    opciones_navegacion = [
        ("inicio", "home", "Inicio"),
        ("balance", "receipt_long", "Balance"),
        ("presupuestos", "pie_chart", "Control de gastos"),
        ("ahorros", "savings", "Ahorros"),
        ("suscripciones", "subscriptions", "Suscripciones"),
        ("prestamos", "account_balance", "Préstamos"),
        ("por_cobrar", "handshake", "Por cobrar"),
        ("creditos", "credit_card", "Créditos"),
        ("bancos", "account_balance_wallet", "Cuentas"),
        ("transferencias", "swap_horiz", "Transferencias"),
    ]
    controles_navegacion = []
    for seccion, icono, etiqueta in opciones_navegacion:
        boton_nav = ft.IconButton(
            icon=icono,
            tooltip=etiqueta,
            icon_size=25,
            width=58,
            height=52,
            icon_color=colores["texto_secundario"],
            on_click=lambda e, destino=seccion: navegar_a(destino),
        )
        botones_navegacion[seccion] = boton_nav
        controles_navegacion.append(boton_nav)
    page.navigation_bar = ft.Container(
        content=ft.Row(controls=controles_navegacion, spacing=4, scroll=ft.ScrollMode.AUTO),
        height=64,
        padding=ft.padding.symmetric(horizontal=8, vertical=4),
        bgcolor=colores["tarjeta"],
        border=ft.border.only(top=ft.BorderSide(1, colores["borde"])),
    )

    # Botón Flotante
    page.floating_action_button = ft.FloatingActionButton(
        icon="add",
        bgcolor=colores["azul"],
        foreground_color="white",
        on_click=abrir_agregar
    )
    page.floating_action_button.visible = False
    page.navigation_bar.visible = False

    # Agregar BottomSheets al overlay
    page.overlay.append(bottom_sheet_movimiento)
    page.overlay.append(bottom_sheet_suscripcion)
    page.overlay.append(bottom_sheet_prestamo)
    page.overlay.append(bottom_sheet_pago_prestamo)
    page.overlay.append(bottom_sheet_credito)
    page.overlay.append(bottom_sheet_pago_credito)
    page.overlay.append(bottom_sheet_cambiar_pin)
    page.overlay.append(picker_recuperar_pin)
    page.overlay.append(bottom_sheet_ahorro)
    page.overlay.append(bottom_sheet_monto_ahorro)
    page.overlay.append(bottom_sheet_banco)
    page.overlay.append(bottom_sheet_monto_banco)
    page.overlay.append(bottom_sheet_mas)
    page.overlay.append(dialogo_confirmacion)
    page.overlay.append(dialogo_restauracion)
    
    # =====================================================
    # PANTALLA DE LOGIN (PIN)
    # =====================================================
    
    contenedor_login.content = ft.Container(
        content=ft.Column([
            ft.Container(height=80),
            ft.Icon("lock", size=80, color="blue700"),
            ft.Container(height=20),
            txt_pin_titulo,
            txt_pin_instruccion,
            ft.Container(height=30),
            fila_pin_inputs,
            bloque_pregunta_pin,
            bloque_recuperacion_pin,
            ft.Container(height=10),
            txt_pin_mensaje,
            ft.Container(height=30),
            btn_saltar_pin,
            btn_recuperar_pin,
        ], horizontal_alignment=ft.CrossAxisAlignment.CENTER),
        padding=30,
        expand=True,
        bgcolor=colores["fondo"]
    )
    
    # Configurar título según si hay PIN
    try:
        if db.tiene_pin():
            txt_pin_titulo.value = "Ingresa tu PIN"
            txt_pin_instruccion.value = "Ingresa 4 dígitos"
        else:
            txt_pin_titulo.value = "Crea tu PIN de seguridad"
            txt_pin_instruccion.value = "Elige un PIN de 4 dígitos para proteger tus datos."
    except:
        txt_pin_titulo.value = "Ingresa tu PIN"
    
    # Agregar contenedor de la app
    contenedor_app.content = contenedor_principal

    def actualizar_al_volver_a_la_app(e: ft.AppLifecycleStateChangeEvent):
        # El widget Android guarda movimientos desde una Activity nativa. Al
        # volver a Flet, reconstruimos la vista para leer los datos recientes.
        if (
            e.state == ft.AppLifecycleState.RESUME
            and app_desbloqueada[0]
            and not contenedor_onboarding.visible
        ):
            actualizar_vista()

    page.on_app_lifecycle_state_change = actualizar_al_volver_a_la_app

    # Usar un Stack para manejar las vistas superpuestas
    main_stack = ft.Stack([
        contenedor_app,
        contenedor_onboarding,
        contenedor_login,
    ], expand=True)
    
    page.add(main_stack)
    aplicar_texto_blanco_modo_oscuro()
    page.update()

# Ejecutar la app
if __name__ == "__main__":
    ft.app(target=main)
