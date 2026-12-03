# FINANZAPP

Aplicación web para administrar tiendas, clientes, compras al crédito, obligaciones y pagos.

## Requisitos
- Python 3.10 o superior
- Visual Studio Code

## Instalación en Windows (PowerShell)

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env
python run.py
```

Si PowerShell bloquea la activación del entorno, puedes ejecutar:
```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
.\.venv\Scripts\Activate.ps1
```

Abre en el navegador: http://127.0.0.1:5000

## Inicializar la base de datos y crear usuario de prueba

En otra terminal, con el entorno virtual activado:
```powershell
flask --app run.py init-db
```

Credenciales iniciales:
- Usuario: `admin`
- Contraseña: `Admin123*`

Cambia esta contraseña antes de usar el sistema con información real.

## Estructura

- `app/__init__.py`: creación y configuración de Flask.
- `app/models.py`: entidades y relaciones de SQLAlchemy.
- `app/auth/`: inicio y cierre de sesión.
- `app/main/`: panel principal.
- `app/templates/`: vistas HTML.
- `app/static/`: CSS y JavaScript.
- `instance/`: base de datos SQLite local (se crea automáticamente).

## Alcance de esta primera versión
Esta entrega crea la estructura, autenticación básica y modelo de datos. Los módulos de registro de tiendas, productos, clientes, compras, cálculo financiero y pagos se implementarán sobre esta base.

## Consideraciones financieras
El modelo conserva tasas con precisión decimal y montos con dos decimales. Los cálculos financieros deben implementarse con `Decimal`, base comercial de 360 días y meses de 30 días, según el enunciado del curso. No se debe utilizar `float` para cálculos monetarios.
