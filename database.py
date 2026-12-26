# database.py - Módulo de base de datos para JFinanzas
import sqlite3
import datetime
import hashlib
import json
import hmac
import secrets


class Database:
    def __init__(self, db_path="finanzas.db"):
        self.db_path = db_path
        # Nunca sustituir silenciosamente la base persistente por una temporal:
        # eso haría que la app pareciera funcionar mientras pierde los datos al cerrarse.
        self.conn = sqlite3.connect(db_path, check_same_thread=False, timeout=10)
        self.create_table()

    def create_table(self):
        cursor = self.conn.cursor()
        # Tabla de configuración de la app
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS configuracion (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                clave TEXT UNIQUE NOT NULL,
                valor TEXT
            )
        """)
        # Tabla de presupuestos por categoría
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS presupuestos (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                categoria TEXT UNIQUE NOT NULL,
                limite REAL NOT NULL,
                mes INTEGER,
                anio INTEGER
            )
        """)
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS categorias_personalizadas (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                nombre TEXT NOT NULL UNIQUE,
                tipo TEXT NOT NULL DEFAULT 'gasto'
            )
        """)
        # Tabla de movimientos (solo personal)
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS movimientos (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                tipo TEXT,
                categoria TEXT,
                monto REAL,
                descripcion TEXT,
                fecha TEXT,
                medio_pago TEXT NOT NULL DEFAULT 'efectivo',
                cuenta_bancaria_id INTEGER,
                credito_id INTEGER
            )
        """)
        # Tabla de suscripciones
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS suscripciones (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                nombre TEXT NOT NULL,
                monto REAL NOT NULL,
                dia_cobro INTEGER,
                activa INTEGER DEFAULT 1
            )
        """)
        # Tabla de préstamos
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS prestamos (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                banco TEXT NOT NULL,
                monto_total REAL NOT NULL,
                monto_pagado REAL DEFAULT 0,
                cuota_mensual REAL NOT NULL,
                dia_pago INTEGER,
                fecha_inicio TEXT,
                activo INTEGER DEFAULT 1
            )
        """)
        # Tabla de ahorros
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS ahorros (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                nombre TEXT NOT NULL,
                meta REAL NOT NULL,
                monto_actual REAL DEFAULT 0,
                fecha_inicio TEXT,
                completado INTEGER DEFAULT 0
            )
        """)
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS ahorro_operaciones (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                ahorro_id INTEGER NOT NULL,
                tipo TEXT NOT NULL,
                monto REAL NOT NULL,
                cuenta_bancaria_id INTEGER,
                fecha TEXT NOT NULL
            )
        """)
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS cuentas_por_cobrar (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                persona TEXT NOT NULL,
                concepto TEXT,
                monto REAL NOT NULL,
                fecha TEXT NOT NULL,
                vencimiento TEXT,
                desembolsado INTEGER DEFAULT 0,
                medio_pago TEXT,
                cuenta_bancaria_id INTEGER
            )
        """)
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS cobros_personales (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                deuda_id INTEGER NOT NULL,
                monto REAL NOT NULL,
                fecha TEXT NOT NULL,
                medio_pago TEXT,
                cuenta_bancaria_id INTEGER
            )
        """)
        # Tabla de compras a crédito
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS creditos (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                descripcion TEXT NOT NULL,
                banco TEXT NOT NULL,
                monto_total REAL NOT NULL,
                meses_sin_intereses INTEGER NOT NULL,
                cuota_mensual REAL NOT NULL,
                meses_pagados INTEGER DEFAULT 0,
                fecha_compra TEXT,
                tasa_interes REAL DEFAULT 0,
                pagado INTEGER DEFAULT 0,
                cuenta_bancaria_id INTEGER,
                movimiento_id INTEGER
            )
        """)
        # Tabla de cuentas bancarias
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS cuentas_bancarias (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                nombre_banco TEXT NOT NULL,
                tipo_cuenta TEXT NOT NULL,
                saldo REAL DEFAULT 0,
                limite_credito REAL DEFAULT 0,
                fecha_creacion TEXT,
                activa INTEGER DEFAULT 1
            )
        """)
        # Tabla de transferencias entre cuentas
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS transferencias (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                cuenta_origen INTEGER,
                cuenta_destino INTEGER,
                monto REAL NOT NULL,
                fecha TEXT,
                descripcion TEXT,
                credito_id INTEGER,
                FOREIGN KEY (cuenta_origen) REFERENCES cuentas_bancarias(id),
                FOREIGN KEY (cuenta_destino) REFERENCES cuentas_bancarias(id)
            )
        """)
        # Migración aditiva para conservar las bases de datos ya existentes.
        columnas_nuevas = {
            "cuentas_por_cobrar": {
                "archivada": "INTEGER DEFAULT 0",
                "desembolsado": "INTEGER DEFAULT 0",
                "medio_pago": "TEXT",
                "cuenta_bancaria_id": "INTEGER",
            },
            "cobros_personales": {
                "medio_pago": "TEXT",
                "cuenta_bancaria_id": "INTEGER",
            },
            "movimientos": {
                # NULL conserva el desconocimiento del medio de pago de los registros viejos.
                "medio_pago": "TEXT",
                "cuenta_bancaria_id": "INTEGER",
                "credito_id": "INTEGER",
            },
            "creditos": {
                "monto_abonado": "REAL DEFAULT 0",
                "cuenta_bancaria_id": "INTEGER",
                "movimiento_id": "INTEGER",
            },
            "transferencias": {
                "credito_id": "INTEGER",
            },
        }
        for tabla, columnas in columnas_nuevas.items():
            cursor.execute(f"PRAGMA table_info({tabla})")
            existentes = {fila[1] for fila in cursor.fetchall()}
            for columna, definicion in columnas.items():
                if columna not in existentes:
                    cursor.execute(f"ALTER TABLE {tabla} ADD COLUMN {columna} {definicion}")

        # Acelera el cálculo de gastos por categoría en la vista de control.
        cursor.execute(
            "CREATE INDEX IF NOT EXISTS idx_movimientos_tipo_fecha_categoria "
            "ON movimientos(tipo, fecha, categoria)"
        )

        self.conn.commit()
    
    # --- Métodos de Configuración ---
    
    def obtener_config(self, clave, default=None):
        try:
            cursor = self.conn.cursor()
            cursor.execute("SELECT valor FROM configuracion WHERE clave = ?", (clave,))
            result = cursor.fetchone()
            return result[0] if result else default
        except:
            return default
    
    def guardar_config(self, clave, valor):
        try:
            cursor = self.conn.cursor()
            cursor.execute("INSERT OR REPLACE INTO configuracion (clave, valor) VALUES (?, ?)", (clave, valor))
            self.conn.commit()
            return True
        except:
            return False
    
    def verificar_pin(self, pin):
        pin_guardado = self.obtener_config("pin_hash")
        if not pin_guardado:
            return True
        bloqueado_hasta = float(self.obtener_config("pin_bloqueado_hasta", "0") or 0)
        ahora = datetime.datetime.now().timestamp()
        if ahora < bloqueado_hasta:
            return False
        if pin_guardado.startswith("pbkdf2_sha256$"):
            _, iteraciones, sal, hash_guardado = pin_guardado.split("$", 3)
            hash_calculado = hashlib.pbkdf2_hmac(
                "sha256", pin.encode(), bytes.fromhex(sal), int(iteraciones)
            ).hex()
            correcto = hmac.compare_digest(hash_calculado, hash_guardado)
        else:
            # Mantiene compatibilidad con los PIN SHA-256 guardados por versiones anteriores.
            correcto = hmac.compare_digest(hashlib.sha256(pin.encode()).hexdigest(), pin_guardado)
            if correcto:
                self.guardar_pin(pin)
        intentos = int(self.obtener_config("pin_intentos", "0") or 0)
        if correcto:
            self.guardar_config("pin_intentos", "0")
            self.guardar_config("pin_bloqueado_hasta", "0")
            return True
        intentos += 1
        if intentos >= 5:
            self.guardar_config("pin_intentos", "0")
            self.guardar_config("pin_bloqueado_hasta", str(ahora + 30))
        else:
            self.guardar_config("pin_intentos", str(intentos))
        return False
    
    def guardar_pin(self, pin):
        sal = secrets.token_bytes(16)
        iteraciones = 310000
        hash_pin = hashlib.pbkdf2_hmac("sha256", pin.encode(), sal, iteraciones).hex()
        pin_guardado = f"pbkdf2_sha256${iteraciones}${sal.hex()}${hash_pin}"
        return self.guardar_config("pin_hash", pin_guardado)
    
    def tiene_pin(self):
        return self.obtener_config("pin_hash") is not None

    def borrar_pin(self):
        """Elimina el PIN al validar un respaldo durante el proceso de recuperación."""
        try:
            self.conn.execute("DELETE FROM configuracion WHERE clave IN ('pin_hash', 'pin_intentos', 'pin_bloqueado_hasta')")
            self.conn.commit()
            return True
        except Exception as e:
            self.conn.rollback()
            print(f"Error al borrar PIN: {e}")
            return False

    @staticmethod
    def _normalizar_respuesta_seguridad(respuesta):
        return " ".join((respuesta or "").strip().casefold().split())

    def guardar_pin_y_pregunta(self, pin, pregunta, respuesta):
        """Guarda PIN y recuperación en una transacción, sin guardar la respuesta legible."""
        if len(pin) != 4 or not pin.isdigit() or not pregunta or not self._normalizar_respuesta_seguridad(respuesta):
            return False
        try:
            iteraciones = 310000
            sal_pin = secrets.token_bytes(16)
            sal_respuesta = secrets.token_bytes(16)
            hash_pin = hashlib.pbkdf2_hmac("sha256", pin.encode(), sal_pin, iteraciones).hex()
            respuesta_normalizada = self._normalizar_respuesta_seguridad(respuesta)
            hash_respuesta = hashlib.pbkdf2_hmac("sha256", respuesta_normalizada.encode(), sal_respuesta, iteraciones).hex()
            cursor = self.conn.cursor()
            cursor.execute("BEGIN IMMEDIATE")
            configuracion = {
                "pin_hash": f"pbkdf2_sha256${iteraciones}${sal_pin.hex()}${hash_pin}",
                "pregunta_pin": pregunta,
                "respuesta_pin_hash": f"pbkdf2_sha256${iteraciones}${sal_respuesta.hex()}${hash_respuesta}",
                "pin_intentos": "0",
                "pin_bloqueado_hasta": "0",
            }
            for clave, valor in configuracion.items():
                cursor.execute("INSERT OR REPLACE INTO configuracion (clave, valor) VALUES (?, ?)", (clave, valor))
            self.conn.commit()
            return True
        except Exception as e:
            self.conn.rollback()
            print(f"Error al guardar PIN y pregunta: {e}")
            return False

    def tiene_pregunta_seguridad(self):
        return bool(self.obtener_config("pregunta_pin") and self.obtener_config("respuesta_pin_hash"))

    def obtener_pregunta_seguridad(self):
        return self.obtener_config("pregunta_pin")

    def verificar_respuesta_seguridad(self, pregunta, respuesta):
        pregunta_guardada = self.obtener_config("pregunta_pin")
        respuesta_guardada = self.obtener_config("respuesta_pin_hash")
        if not pregunta_guardada or not respuesta_guardada or pregunta != pregunta_guardada:
            return False
        try:
            _, iteraciones, sal, hash_guardado = respuesta_guardada.split("$", 3)
            respuesta = self._normalizar_respuesta_seguridad(respuesta)
            hash_calculado = hashlib.pbkdf2_hmac(
                "sha256", respuesta.encode(), bytes.fromhex(sal), int(iteraciones)
            ).hex()
            return hmac.compare_digest(hash_calculado, hash_guardado)
        except Exception:
            return False
    
    def es_primera_vez(self):
        return self.obtener_config("onboarding_completado") != "1"
    
    def completar_onboarding(self):
        return self.guardar_config("onboarding_completado", "1")
    
    def obtener_tema(self):
        return self.obtener_config("tema", "light")
    
    def guardar_tema(self, tema):
        return self.guardar_config("tema", tema)
    
    # --- Métodos de Presupuestos ---
    
    def agregar_presupuesto(self, categoria, limite):
        try:
            cursor = self.conn.cursor()
            ahora = datetime.datetime.now()
            cursor.execute("""
                INSERT OR REPLACE INTO presupuestos (categoria, limite, mes, anio) 
                VALUES (?, ?, ?, ?)
            """, (categoria, limite, ahora.month, ahora.year))
            self.conn.commit()
            return True
        except Exception as e:
            print(f"Error al agregar presupuesto: {e}")
            return False
    
    def obtener_presupuestos(self):
        try:
            cursor = self.conn.cursor()
            cursor.execute("SELECT * FROM presupuestos ORDER BY categoria")
            return cursor.fetchall()
        except:
            return []
    
    def obtener_gasto_categoria_mes(self, categoria, mes=None, anio=None):
        try:
            if mes is None:
                mes = datetime.datetime.now().month
            if anio is None:
                anio = datetime.datetime.now().year
            
            cursor = self.conn.cursor()
            inicio = datetime.date(anio, mes, 1)
            siguiente = datetime.date(anio + (mes == 12), 1 if mes == 12 else mes + 1, 1)
            cursor.execute("""
                SELECT COALESCE(SUM(monto), 0) FROM movimientos
                WHERE tipo = 'gasto' AND categoria = ? AND fecha >= ? AND fecha < ?
            """, (categoria, inicio.isoformat(), siguiente.isoformat()))
            result = cursor.fetchone()[0]
            return result if result else 0
        except:
            return 0

    def obtener_gastos_por_categoria_mes(self, mes=None, anio=None):
        """Devuelve los gastos del mes agrupados, con una sola lectura de movimientos."""
        try:
            ahora = datetime.date.today()
            mes = mes or ahora.month
            anio = anio or ahora.year
            inicio = datetime.date(anio, mes, 1)
            siguiente = datetime.date(anio + (mes == 12), 1 if mes == 12 else mes + 1, 1)
            cursor = self.conn.cursor()
            cursor.execute("""
                SELECT categoria, COALESCE(SUM(monto), 0)
                FROM movimientos
                WHERE tipo = 'gasto' AND fecha >= ? AND fecha < ?
                GROUP BY categoria
            """, (inicio.isoformat(), siguiente.isoformat()))
            return {categoria: monto for categoria, monto in cursor.fetchall()}
        except Exception as e:
            print(f"Error al resumir gastos por categoría: {e}")
            return {}
    
    def borrar_presupuesto(self, id_presupuesto):
        try:
            cursor = self.conn.cursor()
            cursor.execute("DELETE FROM presupuestos WHERE id = ?", (id_presupuesto,))
            self.conn.commit()
            return True
        except:
            return False
    
    # --- Métodos de Transferencias ---
    
    def realizar_transferencia(self, cuenta_origen, cuenta_destino, monto, descripcion=""):
        try:
            cursor = self.conn.cursor()
            if monto <= 0 or cuenta_origen == cuenta_destino:
                return False
            cursor.execute("BEGIN IMMEDIATE")
            cursor.execute("SELECT tipo_cuenta FROM cuentas_bancarias WHERE id = ? AND activa = 1", (cuenta_origen,))
            origen = cursor.fetchone()
            cursor.execute("SELECT tipo_cuenta FROM cuentas_bancarias WHERE id = ? AND activa = 1", (cuenta_destino,))
            destino = cursor.fetchone()
            tipo_origen = str(origen[0] or "").casefold().replace("é", "e") if origen else ""
            tipo_destino = str(destino[0] or "").casefold().replace("é", "e") if destino else ""
            if not origen or not destino or "credito" in tipo_origen or "credit" in tipo_origen or "credito" in tipo_destino or "credit" in tipo_destino:
                self.conn.rollback()
                return False
            cursor.execute("UPDATE cuentas_bancarias SET saldo = saldo - ? WHERE id = ?", (monto, cuenta_origen))
            cursor.execute("UPDATE cuentas_bancarias SET saldo = saldo + ? WHERE id = ?", (monto, cuenta_destino))
            fecha = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
            cursor.execute("""
                INSERT INTO transferencias (cuenta_origen, cuenta_destino, monto, fecha, descripcion)
                VALUES (?, ?, ?, ?, ?)
            """, (cuenta_origen, cuenta_destino, monto, fecha, descripcion))
            self.conn.commit()
            return True
        except Exception as e:
            self.conn.rollback()
            print(f"Error en transferencia: {e}")
            return False
    
    def obtener_transferencias(self):
        try:
            cursor = self.conn.cursor()
            cursor.execute("""
                SELECT t.id, c1.nombre_banco, c2.nombre_banco, t.monto, t.fecha, t.descripcion
                FROM transferencias t
                LEFT JOIN cuentas_bancarias c1 ON t.cuenta_origen = c1.id
                LEFT JOIN cuentas_bancarias c2 ON t.cuenta_destino = c2.id
                ORDER BY t.fecha DESC
            """)
            return cursor.fetchall()
        except:
            return []
    
    # --- Métodos de Estadísticas para Gráficos ---
    
    def obtener_gastos_por_categoria(self, mes=None, anio=None):
        try:
            if mes is None:
                mes = datetime.datetime.now().month
            if anio is None:
                anio = datetime.datetime.now().year
            
            cursor = self.conn.cursor()
            cursor.execute("""
                SELECT categoria, SUM(monto) as total
                FROM movimientos 
                WHERE tipo = 'gasto' 
                AND strftime('%m', fecha) = ? AND strftime('%Y', fecha) = ?
                GROUP BY categoria
                ORDER BY total DESC
            """, (f"{mes:02d}", str(anio)))
            return cursor.fetchall()
        except:
            return []
    
    def obtener_balance_ultimos_meses(self, num_meses=6):
        try:
            resultados = []
            ahora = datetime.datetime.now()
            
            for i in range(num_meses - 1, -1, -1):
                fecha = ahora - datetime.timedelta(days=i*30)
                mes = fecha.month
                anio = fecha.year
                
                ingresos, gastos = self.obtener_balance_mensual(mes, anio)
                resultados.append({
                    "mes": fecha.strftime("%b"),
                    "anio": anio,
                    "ingresos": ingresos,
                    "gastos": gastos
                })
            
            return resultados
        except:
            return []
    
    # --- Métodos de Edición ---
    
    def editar_movimiento(self, id_mov, tipo, categoria, monto, descripcion):
        try:
            cursor = self.conn.cursor()
            cursor.execute("""
                UPDATE movimientos SET tipo = ?, categoria = ?, monto = ?, descripcion = ?
                WHERE id = ?
            """, (tipo, categoria, monto, descripcion, id_mov))
            self.conn.commit()
            return True
        except:
            return False
    
    def editar_suscripcion(self, id_sub, nombre, monto, dia_cobro):
        try:
            cursor = self.conn.cursor()
            cursor.execute("""
                UPDATE suscripciones SET nombre = ?, monto = ?, dia_cobro = ?
                WHERE id = ?
            """, (nombre, monto, dia_cobro, id_sub))
            self.conn.commit()
            return True
        except:
            return False
    
    def editar_prestamo(self, id_pres, banco, monto_total, cuota_mensual, dia_pago):
        try:
            cursor = self.conn.cursor()
            cursor.execute("""
                UPDATE prestamos SET banco = ?, monto_total = ?, cuota_mensual = ?, dia_pago = ?
                WHERE id = ?
            """, (banco, monto_total, cuota_mensual, dia_pago, id_pres))
            self.conn.commit()
            return True
        except:
            return False
    
    def editar_ahorro(self, id_aho, nombre, meta):
        try:
            cursor = self.conn.cursor()
            cursor.execute("""
                UPDATE ahorros SET nombre = ?, meta = ?
                WHERE id = ?
            """, (nombre, meta, id_aho))
            self.conn.commit()
            return True
        except:
            return False
    
    def editar_credito(self, id_cred, descripcion, banco, monto_total, meses_plazo, tasa_interes):
        try:
            cursor = self.conn.cursor()
            if tasa_interes > 0:
                tasa_mensual = tasa_interes / 100
                cuota_mensual = monto_total * (tasa_mensual * pow(1 + tasa_mensual, meses_plazo)) / (pow(1 + tasa_mensual, meses_plazo) - 1)
            else:
                cuota_mensual = monto_total / meses_plazo if meses_plazo > 0 else monto_total
            
            cursor.execute("""
                UPDATE creditos SET descripcion = ?, banco = ?, monto_total = ?, 
                meses_sin_intereses = ?, cuota_mensual = ?, tasa_interes = ?
                WHERE id = ?
            """, (descripcion, banco, monto_total, meses_plazo, cuota_mensual, tasa_interes, id_cred))
            self.conn.commit()
            return True
        except:
            return False
    
    def editar_cuenta_bancaria(self, id_cuenta, nombre_banco, tipo_cuenta, limite_credito):
        try:
            cursor = self.conn.cursor()
            cursor.execute("""
                UPDATE cuentas_bancarias SET nombre_banco = ?, tipo_cuenta = ?, limite_credito = ?
                WHERE id = ?
            """, (nombre_banco, tipo_cuenta, limite_credito, id_cuenta))
            self.conn.commit()
            return True
        except:
            return False
    
    # --- Métodos de Búsqueda ---
    
    def buscar_movimientos(self, texto="", categoria=None, tipo=None, fecha_desde=None, fecha_hasta=None):
        try:
            cursor = self.conn.cursor()
            query = (
                "SELECT m.id, m.tipo, m.categoria, m.monto, m.descripcion, m.fecha, "
                "m.medio_pago, c.nombre_banco "
                "FROM movimientos m LEFT JOIN cuentas_bancarias c "
                "ON c.id = m.cuenta_bancaria_id WHERE 1=1"
            )
            params = []
            
            if texto:
                query += " AND (m.descripcion LIKE ? OR m.categoria LIKE ?)"
                params.extend([f"%{texto}%", f"%{texto}%"])
            
            if categoria:
                query += " AND m.categoria = ?"
                params.append(categoria)
            
            if tipo:
                query += " AND m.tipo = ?"
                params.append(tipo)
            
            if fecha_desde:
                query += " AND m.fecha >= ?"
                params.append(fecha_desde)
            
            if fecha_hasta:
                query += " AND m.fecha <= ?"
                params.append(fecha_hasta)
            
            query += " ORDER BY m.id DESC"
            cursor.execute(query, params)
            return cursor.fetchall()
        except:
            return []
    
    # --- Backup y Restauración ---
    
    def exportar_datos(self):
        try:
            cursor = self.conn.cursor()
            datos = {}
            
            tablas = ['movimientos', 'suscripciones', 'prestamos', 'ahorros', 'creditos', 'cuentas_bancarias', 'presupuestos', 'transferencias', 'categorias_personalizadas', 'ahorro_operaciones', 'cuentas_por_cobrar', 'cobros_personales']
            
            for tabla in tablas:
                cursor.execute(f"SELECT * FROM {tabla}")
                columnas = [description[0] for description in cursor.description]
                filas = cursor.fetchall()
                datos[tabla] = [dict(zip(columnas, fila)) for fila in filas]
            
            return json.dumps(datos, indent=2, ensure_ascii=False)
        except Exception as e:
            print(f"Error al exportar: {e}")
            return None
    
    def importar_datos(self, json_data):
        try:
            datos = json.loads(json_data)
            cursor = self.conn.cursor()
            tablas_permitidas = {"movimientos", "suscripciones", "prestamos", "ahorros", "creditos", "cuentas_bancarias", "presupuestos", "transferencias", "categorias_personalizadas", "ahorro_operaciones", "cuentas_por_cobrar", "cobros_personales"}
            tablas_requeridas = {"movimientos", "suscripciones", "prestamos", "ahorros", "creditos", "cuentas_bancarias", "presupuestos", "transferencias"}
            if not isinstance(datos, dict) or not tablas_requeridas.issubset(datos) or not set(datos).issubset(tablas_permitidas):
                return False
            # Compatibilidad con respaldos antiguos, que no incluían categorías personalizadas.
            datos.setdefault("categorias_personalizadas", [])
            datos.setdefault("ahorro_operaciones", [])
            datos.setdefault("cuentas_por_cobrar", [])
            datos.setdefault("cobros_personales", [])

            # Valida toda la estructura antes de modificar nada. Los respaldos
            # exportados incluyen listas vacías para tablas sin registros.
            filas_validadas = {}
            for tabla, registros in datos.items():
                if not isinstance(registros, list):
                    return False
                cursor.execute(f"PRAGMA table_info({tabla})")
                columnas_validas = {fila[1] for fila in cursor.fetchall()}
                if not columnas_validas:
                    return False
                for registro in registros:
                    if not isinstance(registro, dict) or not registro or not set(registro).issubset(columnas_validas):
                        return False
                filas_validadas[tabla] = registros

            cursor.execute("BEGIN IMMEDIATE")
            for tabla, registros in filas_validadas.items():
                cursor.execute(f"DELETE FROM {tabla}")
                for registro in registros:
                    columnas = ', '.join(registro.keys())
                    placeholders = ', '.join(['?' for _ in registro])
                    valores = list(registro.values())
                    if not columnas:
                        continue
                    cursor.execute(f"INSERT OR REPLACE INTO {tabla} ({columnas}) VALUES ({placeholders})", valores)
            self.conn.commit()
            return True
        except Exception as e:
            self.conn.rollback()
            print(f"Error al importar: {e}")
            return False

    def obtener_categorias_personalizadas(self, tipo=None):
        try:
            cursor = self.conn.cursor()
            if tipo:
                cursor.execute("SELECT nombre, tipo FROM categorias_personalizadas WHERE tipo = ? ORDER BY nombre", (tipo,))
            else:
                cursor.execute("SELECT nombre, tipo FROM categorias_personalizadas ORDER BY nombre")
            return cursor.fetchall()
        except Exception as e:
            print(f"Error al obtener categorías personalizadas: {e}")
            return []

    def agregar_categoria_personalizada(self, nombre, tipo="gasto"):
        nombre = (nombre or "").strip()
        if not nombre or tipo not in ("gasto", "ingreso"):
            return False
        try:
            self.conn.execute(
                "INSERT OR IGNORE INTO categorias_personalizadas (nombre, tipo) VALUES (?, ?)",
                (nombre, tipo),
            )
            self.conn.commit()
            return True
        except Exception as e:
            print(f"Error al guardar categoría personalizada: {e}")
            return False

    def agregar_movimiento(self, tipo, categoria, monto, descripcion):
        try:
            cursor = self.conn.cursor()
            fecha = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
            cursor.execute("INSERT INTO movimientos (tipo, categoria, monto, descripcion, fecha) VALUES (?, ?, ?, ?, ?)",
                           (tipo, categoria, monto, descripcion, fecha))
            self.conn.commit()
            return True
        except Exception as e:
            print(f"Error al agregar movimiento: {e}")
            return False

    def obtener_movimientos(self):
        try:
            cursor = self.conn.cursor()
            cursor.execute(
                "SELECT m.id, m.tipo, m.categoria, m.monto, m.descripcion, m.fecha, "
                "m.medio_pago, c.nombre_banco "
                "FROM movimientos m LEFT JOIN cuentas_bancarias c "
                "ON c.id = m.cuenta_bancaria_id ORDER BY m.id DESC"
            )
            return cursor.fetchall()
        except Exception as e:
            print(f"Error al obtener movimientos: {e}")
            return []

    def obtener_movimiento_edicion(self, id_movimiento):
        try:
            cursor = self.conn.cursor()
            cursor.execute("SELECT medio_pago, cuenta_bancaria_id, credito_id FROM movimientos WHERE id = ?", (id_movimiento,))
            return cursor.fetchone()
        except Exception:
            return None

    def obtener_balance(self):
        try:
            cursor = self.conn.cursor()
            cursor.execute("SELECT tipo, monto FROM movimientos")
            datos = cursor.fetchall()
            
            ingresos = sum(d[1] for d in datos if d[0] == 'ingreso')
            gastos = sum(d[1] for d in datos if d[0] == 'gasto')
            pagos_manuales = self.conn.execute("""
                SELECT COALESCE(SUM(t.monto),0) FROM transferencias t
                JOIN creditos c ON c.id=t.credito_id WHERE c.movimiento_id IS NULL
            """).fetchone()[0]
            gastos += pagos_manuales
            cobros = self.conn.execute("SELECT COALESCE(SUM(monto),0) FROM cobros_personales").fetchone()[0]
            prestamos = self.conn.execute("SELECT COALESCE(SUM(monto),0) FROM cuentas_por_cobrar WHERE desembolsado=1").fetchone()[0]
            return ingresos + cobros, gastos, (ingresos + cobros - gastos - prestamos)
        except Exception as e:
            print(f"Error al obtener balance: {e}")
            return 0, 0, 0
    
    def obtener_balance_mensual(self, mes, anio):
        try:
            cursor = self.conn.cursor()
            cursor.execute("""
                SELECT tipo, monto FROM movimientos 
                WHERE strftime('%m', fecha) = ? AND strftime('%Y', fecha) = ?
            """, (f"{mes:02d}", str(anio)))
            datos = cursor.fetchall()
            
            ingresos = sum(d[1] for d in datos if d[0] == 'ingreso')
            gastos = sum(d[1] for d in datos if d[0] == 'gasto')
            pagos_manuales = self.conn.execute("""
                SELECT COALESCE(SUM(t.monto),0) FROM transferencias t
                JOIN creditos c ON c.id=t.credito_id WHERE c.movimiento_id IS NULL
                AND strftime('%Y-%m',t.fecha)=?
            """, (f"{anio:04d}-{mes:02d}",)).fetchone()[0]
            gastos += pagos_manuales
            cobros = self.conn.execute(
                "SELECT COALESCE(SUM(monto),0) FROM cobros_personales WHERE strftime('%Y-%m',fecha)=?",
                (f"{anio:04d}-{mes:02d}",),
            ).fetchone()[0]
            return ingresos + cobros, gastos
        except Exception as e:
            print(f"Error al obtener balance mensual: {e}")
            return 0, 0
    
    def obtener_movimientos_mensuales(self, mes, anio):
        try:
            cursor = self.conn.cursor()
            cursor.execute("""
                SELECT id, tipo, categoria, monto, descripcion, fecha 
                FROM movimientos 
                WHERE strftime('%m', fecha) = ? AND strftime('%Y', fecha) = ?
                ORDER BY fecha DESC
            """, (f"{mes:02d}", str(anio)))
            return cursor.fetchall()
        except Exception as e:
            print(f"Error al obtener movimientos mensuales: {e}")
            return []
    
    # --- Métodos para Suscripciones ---
    
    def agregar_suscripcion(self, nombre, monto, dia_cobro):
        try:
            cursor = self.conn.cursor()
            cursor.execute("INSERT INTO suscripciones (nombre, monto, dia_cobro) VALUES (?, ?, ?)",
                           (nombre, monto, dia_cobro))
            self.conn.commit()
            return True
        except Exception as e:
            print(f"Error al agregar suscripción: {e}")
            return False
    
    def obtener_suscripciones(self):
        try:
            cursor = self.conn.cursor()
            cursor.execute("SELECT * FROM suscripciones WHERE activa = 1 ORDER BY dia_cobro")
            return cursor.fetchall()
        except Exception as e:
            print(f"Error al obtener suscripciones: {e}")
            return []
    
    def obtener_total_suscripciones(self):
        try:
            cursor = self.conn.cursor()
            cursor.execute("SELECT SUM(monto) FROM suscripciones WHERE activa = 1")
            result = cursor.fetchone()[0]
            return result if result else 0
        except Exception as e:
            print(f"Error al obtener total de suscripciones: {e}")
            return 0
    
    def borrar_suscripcion(self, id_suscripcion):
        try:
            cursor = self.conn.cursor()
            cursor.execute("UPDATE suscripciones SET activa = 0 WHERE id = ?", (id_suscripcion,))
            self.conn.commit()
            return True
        except Exception as e:
            print(f"Error al borrar suscripción: {e}")
            return False

    def borrar_movimiento(self, id_movimiento):
        try:
            cursor = self.conn.cursor()
            cursor.execute("BEGIN IMMEDIATE")
            cursor.execute(
                "SELECT tipo, monto, medio_pago, cuenta_bancaria_id, credito_id "
                "FROM movimientos WHERE id = ?",
                (id_movimiento,),
            )
            movimiento = cursor.fetchone()
            if not movimiento:
                self.conn.rollback()
                return False

            tipo, monto, medio_pago, cuenta_id, credito_id = movimiento
            if cuenta_id is not None:
                # Deshacer el efecto bancario del movimiento eliminado.
                delta = -monto if tipo == "ingreso" else monto
                cursor.execute(
                    "UPDATE cuentas_bancarias SET saldo = saldo + ? WHERE id = ?",
                    (delta, cuenta_id),
                )
            if credito_id is not None:
                cursor.execute(
                    "SELECT cuenta_origen, cuenta_destino, monto FROM transferencias "
                    "WHERE credito_id = ?",
                    (credito_id,),
                )
                pagos = cursor.fetchall()
                for cuenta_origen, cuenta_destino, monto_pago in pagos:
                    cursor.execute(
                        "UPDATE cuentas_bancarias SET saldo = saldo + ? WHERE id = ?",
                        (monto_pago, cuenta_origen),
                    )
                    cursor.execute(
                        "UPDATE cuentas_bancarias SET saldo = saldo - ? WHERE id = ?",
                        (monto_pago, cuenta_destino),
                    )
                cursor.execute("DELETE FROM transferencias WHERE credito_id = ?", (credito_id,))
                cursor.execute("UPDATE creditos SET pagado = 1 WHERE id = ?", (credito_id,))

            cursor.execute("DELETE FROM movimientos WHERE id = ?", (id_movimiento,))
            self.conn.commit()
            return True
        except Exception as e:
            self.conn.rollback()
            print(f"Error al borrar movimiento: {e}")
            return False

    def editar_movimiento_financiero(self, id_movimiento, tipo, categoria, monto, descripcion, medio_pago, cuenta_id=None):
        """Actualiza un movimiento y recalcula en una transacción su efecto en cuentas."""
        if tipo not in ("ingreso", "gasto") or monto <= 0 or medio_pago not in ("efectivo", "banco"):
            return False, "Por seguridad, una compra con tarjeta registrada no se puede editar aquí."
        if medio_pago == "banco" and cuenta_id is None:
            return False, "Selecciona una cuenta bancaria."
        try:
            cursor = self.conn.cursor()
            cursor.execute("BEGIN IMMEDIATE")
            cursor.execute("SELECT tipo, monto, cuenta_bancaria_id, credito_id FROM movimientos WHERE id = ?", (id_movimiento,))
            anterior = cursor.fetchone()
            if not anterior:
                raise ValueError("El movimiento ya no existe.")
            tipo_anterior, monto_anterior, cuenta_anterior, credito_anterior = anterior
            if credito_anterior is not None:
                raise ValueError("Las compras con tarjeta se administran desde Créditos y no se pueden editar aquí.")
            if cuenta_id is not None:
                cursor.execute("SELECT tipo_cuenta FROM cuentas_bancarias WHERE id = ? AND activa = 1", (cuenta_id,))
                cuenta = cursor.fetchone()
                tipo_cuenta = str(cuenta[0] or "").casefold().replace("é", "e") if cuenta else ""
                if not cuenta or "credito" in tipo_cuenta or "credit" in tipo_cuenta:
                    raise ValueError("Selecciona una cuenta bancaria activa.")
            if cuenta_anterior is not None:
                delta_anterior = monto_anterior if tipo_anterior == "gasto" else -monto_anterior
                cursor.execute("UPDATE cuentas_bancarias SET saldo = saldo + ? WHERE id = ?", (delta_anterior, cuenta_anterior))
            if medio_pago == "banco":
                delta_nuevo = -monto if tipo == "gasto" else monto
                cursor.execute("UPDATE cuentas_bancarias SET saldo = saldo + ? WHERE id = ?", (delta_nuevo, cuenta_id))
            cursor.execute("UPDATE movimientos SET tipo=?, categoria=?, monto=?, descripcion=?, medio_pago=?, cuenta_bancaria_id=? WHERE id=?",
                           (tipo, categoria, monto, descripcion, medio_pago, cuenta_id if medio_pago == "banco" else None, id_movimiento))
            self.conn.commit()
            return True, ""
        except ValueError as e:
            self.conn.rollback()
            return False, str(e)
        except Exception as e:
            self.conn.rollback()
            print(f"Error al editar movimiento: {e}")
            return False, "No se pudo actualizar el movimiento."

    def registrar_movimiento_financiero(
        self, tipo, categoria, monto, descripcion, medio_pago="efectivo", cuenta_id=None, cuotas=1
    ):
        """Registra movimiento y su efecto bancario/crédito en una transacción."""
        if tipo not in ("ingreso", "gasto") or monto <= 0:
            return False, "El tipo de movimiento o el monto no son válidos."
        if medio_pago not in ("efectivo", "banco", "tarjeta_credito"):
            return False, "Selecciona un método de pago válido."
        if medio_pago == "tarjeta_credito" and tipo != "gasto":
            return False, "Las tarjetas de crédito solo se pueden usar para gastos."
        if medio_pago == "tarjeta_credito" and (not isinstance(cuotas, int) or cuotas < 1):
            return False, "Indica una cantidad válida de cuotas."
        if medio_pago != "efectivo" and cuenta_id is None:
            return False, "Selecciona una cuenta para este movimiento."

        try:
            cursor = self.conn.cursor()
            cursor.execute("BEGIN IMMEDIATE")

            cuenta = None
            if cuenta_id is not None:
                cursor.execute(
                    "SELECT nombre_banco, tipo_cuenta, saldo, limite_credito "
                    "FROM cuentas_bancarias WHERE id = ? AND activa = 1",
                    (cuenta_id,),
                )
                cuenta = cursor.fetchone()
                if not cuenta:
                    raise ValueError("La cuenta seleccionada ya no está disponible.")

                nombre_cuenta, tipo_cuenta, saldo, limite = cuenta
                saldo = saldo or 0
                limite = limite or 0
                tipo_cuenta_normalizado = str(tipo_cuenta or "").casefold().replace("é", "e")
                es_tarjeta = "credito" in tipo_cuenta_normalizado or "credit" in tipo_cuenta_normalizado
                if medio_pago == "tarjeta_credito" and not es_tarjeta:
                    raise ValueError("Selecciona una cuenta registrada como tarjeta de crédito.")
                if medio_pago == "banco" and es_tarjeta:
                    raise ValueError("Para pagar con tarjeta, elige el método de tarjeta de crédito.")
                if es_tarjeta and limite > 0 and abs(saldo) + monto > limite:
                    raise ValueError("El gasto supera el crédito disponible de esta tarjeta.")

            fecha = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
            cursor.execute(
                "INSERT INTO movimientos "
                "(tipo, categoria, monto, descripcion, fecha, medio_pago, cuenta_bancaria_id) "
                "VALUES (?, ?, ?, ?, ?, ?, ?)",
                (tipo, categoria, monto, descripcion, fecha, medio_pago, cuenta_id),
            )
            movimiento_id = cursor.lastrowid

            if cuenta_id is not None:
                # Ingresos aumentan el saldo; gastos reducen el saldo o crédito disponible.
                if medio_pago == "tarjeta_credito":
                    cursor.execute(
                        "UPDATE cuentas_bancarias SET saldo = -ABS(saldo) - ? WHERE id = ?",
                        (monto, cuenta_id),
                    )
                else:
                    delta = monto if tipo == "ingreso" else -monto
                    cursor.execute(
                        "UPDATE cuentas_bancarias SET saldo = saldo + ? WHERE id = ?",
                        (delta, cuenta_id),
                    )

            if medio_pago == "tarjeta_credito":
                # Una sola compra vinculada al movimiento original, sin duplicar el gasto.
                cursor.execute(
                    "INSERT INTO creditos "
                    "(descripcion, banco, monto_total, meses_sin_intereses, cuota_mensual, "
                    "fecha_compra, tasa_interes, cuenta_bancaria_id, movimiento_id) "
                    "VALUES (?, ?, ?, ?, ?, ?, 0, ?, ?)",
                    (descripcion, nombre_cuenta, monto, cuotas, monto / cuotas, fecha[:10], cuenta_id, movimiento_id),
                )
                credito_id = cursor.lastrowid
                cursor.execute(
                    "UPDATE movimientos SET credito_id = ? WHERE id = ?",
                    (credito_id, movimiento_id),
                )

            self.conn.commit()
            return True, ""
        except ValueError as e:
            self.conn.rollback()
            return False, str(e)
        except Exception as e:
            self.conn.rollback()
            print(f"Error al registrar movimiento financiero: {e}")
            return False, "No se pudo guardar el movimiento. Intenta de nuevo."
    
    # --- Métodos para Préstamos ---

    def obtener_prestado_personal_mes(self, mes, anio):
        return self.conn.execute("""
            SELECT COALESCE(SUM(monto),0) FROM cuentas_por_cobrar
            WHERE desembolsado=1 AND strftime('%Y-%m',fecha)=?
        """, (f"{anio:04d}-{mes:02d}",)).fetchone()[0]

    def agregar_por_cobrar(self, persona, concepto, monto, vencimiento=None, cuenta_id=None):
        if not persona.strip() or monto <= 0:
            return False
        try:
            self.conn.execute("BEGIN IMMEDIATE")
            if cuenta_id is not None:
                cuenta = self.conn.execute(
                    "SELECT tipo_cuenta,saldo FROM cuentas_bancarias WHERE id=? AND activa=1", (cuenta_id,)
                ).fetchone()
                if not cuenta or "credit" in str(cuenta[0]).lower().replace("é", "e") or (cuenta[1] or 0) < monto:
                    self.conn.rollback()
                    return False
                self.conn.execute("UPDATE cuentas_bancarias SET saldo=saldo-? WHERE id=?", (monto, cuenta_id))
            self.conn.execute("""INSERT INTO cuentas_por_cobrar
                (persona,concepto,monto,fecha,vencimiento,desembolsado,medio_pago,cuenta_bancaria_id)
                VALUES (?,?,?,?,?,1,?,?)""",
                (persona.strip(), concepto, monto, datetime.date.today().isoformat(), vencimiento,
                 "banco" if cuenta_id is not None else "efectivo", cuenta_id))
            self.conn.commit()
            return True
        except Exception:
            self.conn.rollback()
            return False

    def obtener_por_cobrar(self):
        return self.conn.execute("""
            SELECT d.id,d.persona,d.concepto,d.monto,d.fecha,d.vencimiento,COALESCE(SUM(c.monto),0)
            FROM cuentas_por_cobrar d LEFT JOIN cobros_personales c ON c.deuda_id=d.id
            WHERE COALESCE(d.archivada,0)=0 GROUP BY d.id ORDER BY d.id DESC
        """).fetchall()

    def archivar_por_cobrar_saldado(self, deuda_id):
        try:
            cursor = self.conn.execute("""
                UPDATE cuentas_por_cobrar SET archivada=1 WHERE id=?
                AND monto <= (SELECT COALESCE(SUM(monto),0) FROM cobros_personales WHERE deuda_id=?)
            """, (deuda_id, deuda_id))
            self.conn.commit()
            return cursor.rowcount == 1
        except Exception:
            self.conn.rollback()
            return False

    def registrar_cobro_personal(self, deuda_id, monto, cuenta_id=None):
        try:
            self.conn.execute("BEGIN IMMEDIATE")
            saldo = self.conn.execute("""
                SELECT d.monto - COALESCE(SUM(c.monto),0) FROM cuentas_por_cobrar d
                LEFT JOIN cobros_personales c ON c.deuda_id=d.id WHERE d.id=? GROUP BY d.id
            """, (deuda_id,)).fetchone()
            if not saldo or monto <= 0 or monto > saldo[0]:
                self.conn.rollback()
                return False
            if cuenta_id is not None:
                cuenta = self.conn.execute(
                    "SELECT tipo_cuenta FROM cuentas_bancarias WHERE id=? AND activa=1", (cuenta_id,)
                ).fetchone()
                if not cuenta or "credit" in str(cuenta[0]).lower().replace("é", "e"):
                    self.conn.rollback()
                    return False
                self.conn.execute("UPDATE cuentas_bancarias SET saldo=COALESCE(saldo,0)+? WHERE id=?", (monto, cuenta_id))
            self.conn.execute("INSERT INTO cobros_personales (deuda_id,monto,fecha,medio_pago,cuenta_bancaria_id) VALUES (?,?,?,?,?)",
                              (deuda_id, monto, datetime.date.today().isoformat(), "banco" if cuenta_id is not None else "efectivo", cuenta_id))
            self.conn.commit()
            return True
        except Exception:
            self.conn.rollback()
            return False
    
    def agregar_prestamo(self, banco, monto_total, cuota_mensual, dia_pago):
        try:
            cursor = self.conn.cursor()
            fecha_inicio = datetime.datetime.now().strftime("%Y-%m-%d")
            cursor.execute("INSERT INTO prestamos (banco, monto_total, cuota_mensual, dia_pago, fecha_inicio) VALUES (?, ?, ?, ?, ?)",
                           (banco, monto_total, cuota_mensual, dia_pago, fecha_inicio))
            self.conn.commit()
            return True
        except Exception as e:
            print(f"Error al agregar préstamo: {e}")
            return False
    
    def obtener_prestamos(self):
        try:
            cursor = self.conn.cursor()
            cursor.execute("SELECT * FROM prestamos WHERE activo = 1 ORDER BY dia_pago")
            return cursor.fetchall()
        except Exception as e:
            print(f"Error al obtener préstamos: {e}")
            return []
    
    def obtener_total_cuotas_prestamos(self):
        try:
            cursor = self.conn.cursor()
            cursor.execute("SELECT SUM(cuota_mensual) FROM prestamos WHERE activo = 1")
            result = cursor.fetchone()[0]
            return result if result else 0
        except Exception as e:
            print(f"Error al obtener total de cuotas: {e}")
            return 0
    
    def obtener_deuda_total(self):
        try:
            cursor = self.conn.cursor()
            cursor.execute("SELECT SUM(monto_total - monto_pagado) FROM prestamos WHERE activo = 1")
            result = cursor.fetchone()[0]
            return result if result else 0
        except Exception as e:
            print(f"Error al obtener deuda total: {e}")
            return 0
    
    def registrar_pago_prestamo(self, id_prestamo, monto_pago):
        try:
            cursor = self.conn.cursor()
            if monto_pago <= 0:
                return False
            # Comprueba el saldo al guardar, incluso si la pantalla tenía datos anteriores.
            cursor.execute("""
                UPDATE prestamos
                SET monto_pagado = monto_pagado + ?,
                    activo = CASE WHEN monto_pagado + ? >= monto_total THEN 0 ELSE 1 END
                WHERE id = ? AND activo = 1 AND ? <= monto_total - monto_pagado
            """, (monto_pago, monto_pago, id_prestamo, monto_pago))
            self.conn.commit()
            return cursor.rowcount == 1
        except Exception as e:
            self.conn.rollback()
            print(f"Error al registrar pago: {e}")
            return False
    
    def borrar_prestamo(self, id_prestamo):
        try:
            cursor = self.conn.cursor()
            cursor.execute("UPDATE prestamos SET activo = 0 WHERE id = ?", (id_prestamo,))
            self.conn.commit()
            return True
        except Exception as e:
            print(f"Error al borrar préstamo: {e}")
            return False
    
    # --- Métodos para Ahorros ---
    
    def agregar_ahorro(self, nombre, meta, aporte=0, cuenta_id=None):
        try:
            if meta <= 0 or aporte < 0 or aporte > meta:
                return False
            cursor = self.conn.cursor()
            cursor.execute("BEGIN IMMEDIATE")
            if aporte and cuenta_id is not None:
                cuenta = cursor.execute("SELECT tipo_cuenta, saldo FROM cuentas_bancarias WHERE id=? AND activa=1", (cuenta_id,)).fetchone()
                if not cuenta or 'credit' in str(cuenta[0]).lower().replace('é', 'e') or (cuenta[1] or 0) < aporte:
                    self.conn.rollback()
                    return False
                cursor.execute("UPDATE cuentas_bancarias SET saldo=saldo-? WHERE id=?", (aporte, cuenta_id))
            fecha_inicio = datetime.datetime.now().strftime("%Y-%m-%d")
            cursor.execute("INSERT INTO ahorros (nombre, meta, fecha_inicio, monto_actual, completado) VALUES (?, ?, ?, ?, ?)",
                           (nombre, meta, fecha_inicio, aporte, 0))
            if aporte:
                cursor.execute("INSERT INTO ahorro_operaciones (ahorro_id,tipo,monto,cuenta_bancaria_id,fecha) VALUES (?,?,?,?,?)",
                               (cursor.lastrowid, 'aporte', aporte, cuenta_id, datetime.datetime.now().isoformat(sep=' ', timespec='seconds')))
            self.conn.commit()
            return True
        except Exception as e:
            self.conn.rollback()
            print(f"Error al agregar ahorro: {e}")
            return False
    
    def obtener_ahorros(self):
        try:
            cursor = self.conn.cursor()
            cursor.execute("SELECT * FROM ahorros WHERE completado = 0 ORDER BY fecha_inicio DESC")
            return cursor.fetchall()
        except Exception as e:
            print(f"Error al obtener ahorros: {e}")
            return []
    
    def obtener_total_ahorros(self):
        try:
            cursor = self.conn.cursor()
            cursor.execute("SELECT SUM(monto_actual) FROM ahorros WHERE completado = 0")
            result = cursor.fetchone()[0]
            return result if result else 0
        except Exception as e:
            print(f"Error al obtener total de ahorros: {e}")
            return 0

    def obtener_reserva_ahorro_mes(self, mes, anio):
        """Aportes menos retiros del mes; no son gastos de movimientos."""
        try:
            return self.conn.execute("""
                SELECT COALESCE(SUM(CASE WHEN tipo='aporte' THEN monto ELSE -monto END), 0)
                FROM ahorro_operaciones WHERE strftime('%Y-%m', fecha) = ?
            """, (f"{anio:04d}-{mes:02d}",)).fetchone()[0]
        except Exception:
            return 0

    def operar_ahorro_con_origen(self, id_ahorro, monto, cuenta_id=None, retirar=False):
        """Reserva o devuelve dinero sin crear un gasto; actualiza banco y meta juntos."""
        try:
            if monto <= 0:
                return False
            self.conn.execute("BEGIN IMMEDIATE")
            ahorro = self.conn.execute("SELECT meta, monto_actual FROM ahorros WHERE id=?", (id_ahorro,)).fetchone()
            if not ahorro:
                self.conn.rollback()
                return False
            meta, actual = ahorro
            actual = actual or 0
            if monto > (actual if retirar else meta - actual):
                self.conn.rollback()
                return False
            if cuenta_id is not None:
                cuenta = self.conn.execute(
                    "SELECT tipo_cuenta, saldo FROM cuentas_bancarias WHERE id=? AND activa=1", (cuenta_id,)
                ).fetchone()
                if not cuenta or 'credit' in str(cuenta[0]).lower().replace('é', 'e'):
                    self.conn.rollback()
                    return False
                if not retirar and (cuenta[1] or 0) < monto:
                    self.conn.rollback()
                    return False
                self.conn.execute("UPDATE cuentas_bancarias SET saldo=saldo+? WHERE id=?",
                                  (monto if retirar else -monto, cuenta_id))
            nuevo = actual - monto if retirar else actual + monto
            # Una meta alcanzada sigue visible para poder retirar sus fondos.
            self.conn.execute("UPDATE ahorros SET monto_actual=? WHERE id=?", (nuevo, id_ahorro))
            self.conn.execute("INSERT INTO ahorro_operaciones (ahorro_id,tipo,monto,cuenta_bancaria_id,fecha) VALUES (?,?,?,?,?)",
                              (id_ahorro, 'retiro' if retirar else 'aporte', monto, cuenta_id,
                               datetime.datetime.now().isoformat(sep=' ', timespec='seconds')))
            self.conn.commit()
            return True
        except Exception as e:
            self.conn.rollback()
            print(f"Error al operar ahorro: {e}")
            return False
    
    def agregar_monto_ahorro(self, id_ahorro, monto):
        try:
            cursor = self.conn.cursor()
            cursor.execute("SELECT meta, monto_actual FROM ahorros WHERE id = ?", (id_ahorro,))
            result = cursor.fetchone()
            if result:
                meta, monto_actual = result
                nuevo_monto = monto_actual + monto
                
                if nuevo_monto >= meta:
                    cursor.execute("UPDATE ahorros SET monto_actual = ?, completado = 1 WHERE id = ?", 
                                   (meta, id_ahorro))
                else:
                    cursor.execute("UPDATE ahorros SET monto_actual = ? WHERE id = ?", 
                                   (nuevo_monto, id_ahorro))
                self.conn.commit()
                return True
        except Exception as e:
            print(f"Error al agregar monto: {e}")
            return False
    
    def retirar_monto_ahorro(self, id_ahorro, monto):
        try:
            cursor = self.conn.cursor()
            cursor.execute("SELECT monto_actual FROM ahorros WHERE id = ?", (id_ahorro,))
            result = cursor.fetchone()
            if result:
                monto_actual = result[0]
                nuevo_monto = max(0, monto_actual - monto)
                cursor.execute("UPDATE ahorros SET monto_actual = ? WHERE id = ?", 
                               (nuevo_monto, id_ahorro))
                self.conn.commit()
                return True
        except Exception as e:
            print(f"Error al retirar monto: {e}")
            return False
    
    def borrar_ahorro(self, id_ahorro):
        try:
            cursor = self.conn.cursor()
            cursor.execute("UPDATE ahorros SET completado = 1 WHERE id = ?", (id_ahorro,))
            self.conn.commit()
            return True
        except Exception as e:
            print(f"Error al borrar ahorro: {e}")
            return False
    
    # --- Métodos para Compras a Crédito ---
    
    def agregar_credito(self, descripcion, banco, monto_total, meses_plazo, tasa_interes=0):
        try:
            cursor = self.conn.cursor()
            if tasa_interes > 0:
                tasa_mensual = tasa_interes / 100
                cuota_mensual = monto_total * (tasa_mensual * pow(1 + tasa_mensual, meses_plazo)) / (pow(1 + tasa_mensual, meses_plazo) - 1)
            else:
                cuota_mensual = monto_total / meses_plazo if meses_plazo > 0 else monto_total
            
            fecha_compra = datetime.datetime.now().strftime("%Y-%m-%d")
            cursor.execute("INSERT INTO creditos (descripcion, banco, monto_total, meses_sin_intereses, cuota_mensual, fecha_compra, tasa_interes) VALUES (?, ?, ?, ?, ?, ?, ?)",
                           (descripcion, banco, monto_total, meses_plazo, cuota_mensual, fecha_compra, tasa_interes))
            self.conn.commit()
            return True
        except Exception as e:
            print(f"Error al agregar crédito: {e}")
            return False
    
    def obtener_creditos(self):
        try:
            cursor = self.conn.cursor()
            cursor.execute(
                "SELECT id, descripcion, banco, monto_total, meses_sin_intereses, "
                "cuota_mensual, meses_pagados, fecha_compra, tasa_interes, pagado "
                "FROM creditos WHERE pagado = 0 ORDER BY fecha_compra DESC"
            )
            return cursor.fetchall()
        except Exception as e:
            print(f"Error al obtener créditos: {e}")
            return []
    
    def obtener_total_cuotas_creditos(self):
        try:
            cursor = self.conn.cursor()
            cursor.execute("SELECT SUM(cuota_mensual) FROM creditos WHERE pagado = 0")
            result = cursor.fetchone()[0]
            return result if result else 0
        except Exception as e:
            print(f"Error al obtener total de cuotas: {e}")
            return 0

    def obtener_cuotas_creditos_no_registradas_como_gasto(self):
        """Cuotas de créditos manuales, que no tienen un gasto asociado."""
        try:
            cursor = self.conn.cursor()
            cursor.execute(
                "SELECT SUM(cuota_mensual) FROM creditos "
                "WHERE pagado = 0 AND movimiento_id IS NULL"
            )
            return cursor.fetchone()[0] or 0
        except Exception as e:
            print(f"Error al calcular cuotas no asociadas a gastos: {e}")
            return 0

    def obtener_cuotas_creditos_para_mes(self, mes, anio):
        """No vuelve a descontar en el mes de compra un gasto ya registrado."""
        try:
            cursor = self.conn.cursor()
            cursor.execute(
                "SELECT SUM(cuota_mensual) FROM creditos WHERE pagado = 0 AND ("
                "movimiento_id IS NULL OR substr(fecha_compra, 1, 7) != ?) ",
                (f"{anio:04d}-{mes:02d}",),
            )
            # Reserva solo las cuotas que aún no aparecen como pagadas este mes.
            filas = self.conn.execute("""
                SELECT c.cuota_mensual, COALESCE(SUM(t.monto),0)
                FROM creditos c LEFT JOIN transferencias t
                  ON t.credito_id=c.id AND strftime('%Y-%m',t.fecha)=?
                WHERE c.pagado=0 AND (c.movimiento_id IS NULL OR substr(c.fecha_compra,1,7)!=?)
                GROUP BY c.id
            """, (f"{anio:04d}-{mes:02d}", f"{anio:04d}-{mes:02d}")).fetchall()
            return sum(max(0, cuota - pagado) for cuota, pagado in filas)
        except Exception as e:
            print(f"Error al calcular cuotas del mes: {e}")
            return 0

    def obtener_pagos_tarjeta_mes(self, mes, anio):
        """Pagos de tarjeta registrados como transferencias en el mes."""
        try:
            cursor = self.conn.cursor()
            cursor.execute(
                "SELECT SUM(monto) FROM transferencias WHERE credito_id IS NOT NULL "
                "AND strftime('%m', fecha) = ? AND strftime('%Y', fecha) = ?",
                (f"{mes:02d}", str(anio)),
            )
            return cursor.fetchone()[0] or 0
        except Exception as e:
            print(f"Error al calcular pagos de tarjeta del mes: {e}")
            return 0
    
    def obtener_deuda_total_creditos(self):
        try:
            cursor = self.conn.cursor()
            cursor.execute("SELECT meses_sin_intereses, meses_pagados, cuota_mensual FROM creditos WHERE pagado = 0")
            creditos = cursor.fetchall()
            total = sum((meses_totales - meses_pagados) * cuota for meses_totales, meses_pagados, cuota in creditos)
            return total
        except Exception as e:
            print(f"Error al obtener deuda total de créditos: {e}")
            return 0
    
    def obtener_info_pago_credito(self, id_credito):
        try:
            cursor = self.conn.cursor()
            cursor.execute(
                "SELECT descripcion, cuenta_bancaria_id FROM creditos WHERE id = ? AND pagado = 0",
                (id_credito,),
            )
            return cursor.fetchone()
        except Exception as e:
            print(f"Error al consultar el crédito: {e}")
            return None

    def detalle_saldo_credito(self, id_credito):
        return self.conn.execute("""
            SELECT descripcion, cuota_mensual, MAX(monto_total, cuota_mensual * meses_sin_intereses),
                   MAX(COALESCE(monto_abonado,0), meses_pagados * cuota_mensual)
            FROM creditos WHERE id=? AND pagado=0
        """, (id_credito,)).fetchone()

    def registrar_pago_credito(self, id_credito, cuenta_pago_id=None, monto_abono=None):
        try:
            cursor = self.conn.cursor()
            cursor.execute("BEGIN IMMEDIATE")
            cursor.execute(
                "SELECT descripcion, meses_sin_intereses, meses_pagados, cuota_mensual, "
                "cuenta_bancaria_id, monto_total, COALESCE(monto_abonado,0) FROM creditos WHERE id = ? AND pagado = 0",
                (id_credito,),
            )
            result = cursor.fetchone()
            if result:
                descripcion, meses_totales, meses_pagados, cuota, tarjeta_id, total, abonado = result
                abonado = max(abonado, meses_pagados * cuota)
                total = max(total, cuota * meses_totales)
                pendiente = max(0, total - abonado)
                cuota = min(cuota, pendiente) if monto_abono is None else monto_abono
                if cuota <= 0 or cuota > pendiente:
                    self.conn.rollback()
                    return False
                nuevo_abonado = min(total, abonado + cuota)
                nuevos_meses_pagados = min(meses_totales, int(nuevo_abonado / result[3] + 1e-9)) if result[3] > 0 else 0

                if tarjeta_id is None and cuenta_pago_id is not None:
                    cuenta_pago = cursor.execute(
                        "SELECT saldo,tipo_cuenta FROM cuentas_bancarias WHERE id=? AND activa=1",
                        (cuenta_pago_id,),
                    ).fetchone()
                    if not cuenta_pago or "credit" in str(cuenta_pago[1]).lower().replace("é", "e") or (cuenta_pago[0] or 0) < cuota:
                        self.conn.rollback()
                        return False
                    cursor.execute("UPDATE cuentas_bancarias SET saldo=saldo-? WHERE id=?", (cuota, cuenta_pago_id))

                if tarjeta_id is None:
                    cursor.execute(
                        "INSERT INTO transferencias (cuenta_origen,cuenta_destino,monto,fecha,descripcion,credito_id) "
                        "VALUES (?,NULL,?,?,?,?)",
                        (cuenta_pago_id, cuota, datetime.datetime.now().strftime("%Y-%m-%d %H:%M"),
                         f"Pago de crédito: {descripcion}", id_credito),
                    )
                if tarjeta_id is not None:
                    if cuenta_pago_id is not None:
                        cuenta_pago = cursor.execute(
                            "SELECT saldo,tipo_cuenta FROM cuentas_bancarias WHERE id=? AND activa=1",
                            (cuenta_pago_id,),
                        ).fetchone()
                        if not cuenta_pago or "credit" in str(cuenta_pago[1]).lower().replace("é", "e") or (cuenta_pago[0] or 0) < cuota:
                            self.conn.rollback()
                            return False
                    cursor.execute(
                        "SELECT saldo FROM cuentas_bancarias "
                        "WHERE id = ? AND activa = 1 AND tipo_cuenta = 'credito'",
                        (tarjeta_id,),
                    )
                    tarjeta = cursor.fetchone()
                    if not tarjeta:
                        self.conn.rollback()
                        return False

                    fecha = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
                    if cuenta_pago_id is not None:
                        cursor.execute(
                            "UPDATE cuentas_bancarias SET saldo = saldo - ? WHERE id = ?",
                            (cuota, cuenta_pago_id),
                        )
                    cursor.execute(
                        "UPDATE cuentas_bancarias SET saldo = saldo + ? WHERE id = ?",
                        (cuota, tarjeta_id),
                    )
                    cursor.execute(
                        "INSERT INTO transferencias "
                        "(cuenta_origen, cuenta_destino, monto, fecha, descripcion, credito_id) "
                        "VALUES (?, ?, ?, ?, ?, ?)",
                        (cuenta_pago_id, tarjeta_id, cuota, fecha, f"Pago de crédito: {descripcion}", id_credito),
                    )
                
                cursor.execute("UPDATE creditos SET meses_pagados=?, monto_abonado=?, pagado=? WHERE id=?",
                               (nuevos_meses_pagados, nuevo_abonado, int(nuevo_abonado >= total), id_credito))
                self.conn.commit()
                return True
            self.conn.rollback()
        except Exception as e:
            self.conn.rollback()
            print(f"Error al registrar pago de crédito: {e}")
            return False
    
    def borrar_credito(self, id_credito):
        try:
            cursor = self.conn.cursor()
            cursor.execute("SELECT movimiento_id FROM creditos WHERE id = ?", (id_credito,))
            credito = cursor.fetchone()
            if credito and credito[0] is not None:
                # Si el crédito nació de un gasto de Inicio, eliminarlo también
                # revierte el gasto y el saldo de la tarjeta.
                return self.borrar_movimiento(credito[0])
            cursor.execute("UPDATE creditos SET pagado = 1 WHERE id = ?", (id_credito,))
            self.conn.commit()
            return True
        except Exception as e:
            print(f"Error al borrar crédito: {e}")
            return False
    
    # --- Métodos para Cuentas Bancarias ---
    
    def agregar_cuenta_bancaria(self, nombre_banco, tipo_cuenta, saldo_inicial=0, limite_credito=0):
        try:
            if tipo_cuenta == "credito":
                saldo_inicial = -abs(saldo_inicial)
            cursor = self.conn.cursor()
            fecha_creacion = datetime.datetime.now().strftime("%Y-%m-%d")
            cursor.execute("INSERT INTO cuentas_bancarias (nombre_banco, tipo_cuenta, saldo, limite_credito, fecha_creacion) VALUES (?, ?, ?, ?, ?)",
                           (nombre_banco, tipo_cuenta, saldo_inicial, limite_credito, fecha_creacion))
            self.conn.commit()
            return True
        except Exception as e:
            print(f"Error al agregar cuenta bancaria: {e}")
            return False
    
    def obtener_cuentas_bancarias(self):
        try:
            cursor = self.conn.cursor()
            cursor.execute("SELECT * FROM cuentas_bancarias WHERE activa = 1 ORDER BY nombre_banco")
            return cursor.fetchall()
        except Exception as e:
            print(f"Error al obtener cuentas bancarias: {e}")
            return []
    
    def obtener_saldo_total_bancos(self):
        try:
            cursor = self.conn.cursor()
            cursor.execute("SELECT SUM(saldo) FROM cuentas_bancarias WHERE activa = 1")
            result = cursor.fetchone()[0]
            return result if result else 0
        except Exception as e:
            print(f"Error al obtener saldo total: {e}")
            return 0
    
    def actualizar_saldo_cuenta(self, id_cuenta, nuevo_saldo):
        try:
            cursor = self.conn.cursor()
            cursor.execute("UPDATE cuentas_bancarias SET saldo = ? WHERE id = ?", (nuevo_saldo, id_cuenta))
            self.conn.commit()
            return True
        except Exception as e:
            print(f"Error al actualizar saldo: {e}")
            return False
    
    def agregar_monto_cuenta(self, id_cuenta, monto):
        try:
            cursor = self.conn.cursor()
            cursor.execute("SELECT saldo FROM cuentas_bancarias WHERE id = ?", (id_cuenta,))
            result = cursor.fetchone()
            if result:
                nuevo_saldo = result[0] + monto
                return self.actualizar_saldo_cuenta(id_cuenta, nuevo_saldo)
        except Exception as e:
            print(f"Error al agregar monto: {e}")
            return False
    
    def retirar_monto_cuenta(self, id_cuenta, monto):
        try:
            cursor = self.conn.cursor()
            cursor.execute("SELECT saldo FROM cuentas_bancarias WHERE id = ?", (id_cuenta,))
            result = cursor.fetchone()
            if result:
                nuevo_saldo = result[0] - monto
                return self.actualizar_saldo_cuenta(id_cuenta, nuevo_saldo)
        except Exception as e:
            print(f"Error al retirar monto: {e}")
            return False
    
    def borrar_cuenta_bancaria(self, id_cuenta):
        try:
            cursor = self.conn.cursor()
            cursor.execute("UPDATE cuentas_bancarias SET activa = 0 WHERE id = ?", (id_cuenta,))
            self.conn.commit()
            return True
        except Exception as e:
            print(f"Error al borrar cuenta: {e}")
            return False
    
    def close(self):
        if self.conn:
            self.conn.close()
