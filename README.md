# RehabilitAg — Agente de Triage Clínico de Marcha

Agente de IA construido con **LangGraph**, **LangSmith**, **SQLite** (memoria dual) y **MCP** para apoyar a fisioterapeutas en el seguimiento de pacientes mediante el Índice de Simetría (SI %) y notas diarias.

> **Alcance:** Esto es un producto ficticio con fines didácticos. RehabilitAg está concebido como una herramienta de apoyo al triage. No emite diagnósticos médicos ni prescribe medicamentos. Todos los datos utilizados en este proyecto son sintéticos.

## Requisitos previos
- Python 3.11 o 3.12 (recomendado con Miniconda o `venv`).
- Cuenta gratuita en [Groq](https://console.groq.com/) (o Google AI Studio para Gemini).
- Cuenta gratuita en [LangSmith](https://smith.langchain.com/) para trazabilidad.
- Cuenta de Gmail con **Contraseña de aplicación** (Servicio Externo 1: SMTP).

## Instalación paso a paso
1. Clonar el repositorio:
   ```bash
   git clone https://github.com/raggnas/rehabilitag-agent.git
   cd rehabilitag-agent

```

2. Crear y activar el entorno:
```bash
conda create -n rehabilitag python=3.12 -y
conda activate rehabilitag

```


*(Alternativa sin Conda: `python -m venv .venv` y `.\.venv\Scripts\Activate.ps1`)*
3. Instalar dependencias:
```bash
pip install -r requirements.txt

```


4. Configurar variables de entorno:
* Copia `.env_example` a `.env` y llena tus llaves (`GROQ_API_KEY`, `LANGCHAIN_API_KEY`, `GMAIL_USER`, `GMAIL_APP_PASSWORD`, `CLINICIAN_EMAIL`). Nota: GMAIL_APP_PASSWORD se debe poner sin guiones bajos (solo 16 caracteres) en el .env.
* El Servicio Externo 2 (`MCP_SERVER_URL`) ya viene preconfigurado con `https://docs.langchain.com/mcp` y cuenta con *fallback* local automático.



## Ejecución

1. Generar la base de datos SQLite sintética (4 pacientes, 28 sesiones y ejemplos JSON):
```bash
python -m data.seed_data

```


2. Lanzar la interfaz web en Streamlit:
```bash
streamlit run app.py

```



## Pruebas y evaluación

```bash
python -m tests.test_validacion       # Entradas malformadas, PII e inyección indirecta
python -m tests.test_memoria_reinicio # Persistencia tras reinicio de proceso
python -m tests.eval_casos            # 9 casos (normales, límite, error) + trazas LangSmith
python -m tests.eval_guardrails       # Comparación antes vs. después de guardrails
python -m tests.check_secrets         # Auditoría de cero llaves expuestas

```