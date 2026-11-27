"""Genera los dos guiones de exposición (Parte 1 y Parte 2) a partir de la presentación de defensa."""
from pathlib import Path

from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_BREAK
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor

HERE = Path(__file__).resolve().parent
SLIDES = HERE / "diapositivas"
INK = RGBColor(0x11, 0x1A, 0x24)
ACCENT = RGBColor(0x1F, 0x5F, 0xAD)
MUTED = RGBColor(0x55, 0x60, 0x6C)


class Doc:
    def __init__(self):
        d = self.d = Document()
        s = d.sections[0]
        s.page_width, s.page_height = Cm(21), Cm(29.7)
        s.left_margin = s.right_margin = Cm(2.2)
        s.top_margin = s.bottom_margin = Cm(2)
        st = d.styles
        st["Normal"].font.name = "Calibri"
        st["Normal"].font.size = Pt(11.5)
        st["Normal"].element.rPr.rFonts.set(qn("w:eastAsia"), "Calibri")
        st["Normal"].paragraph_format.space_after = Pt(6)
        st["Normal"].paragraph_format.line_spacing = 1.15
        for name, size, color in (("Heading 1", 18, ACCENT), ("Heading 2", 14, INK), ("Heading 3", 12, INK)):
            h = st[name]
            h.font.name = "Calibri"
            h.font.size = Pt(size)
            h.font.bold = True
            h.font.color.rgb = color
            h.element.rPr.rFonts.set(qn("w:eastAsia"), "Calibri")
            h.paragraph_format.space_before = Pt(12)
            h.paragraph_format.space_after = Pt(6)
            h.paragraph_format.keep_with_next = True
        self._footer()

    def _footer(self):
        fp = self.d.sections[0].footer.paragraphs[0]
        fp.alignment = WD_ALIGN_PARAGRAPH.CENTER
        r = fp.add_run()
        for tag, text in (("begin", None), (None, "PAGE"), ("end", None)):
            if tag:
                el = OxmlElement("w:fldChar")
                el.set(qn("w:fldCharType"), tag)
            else:
                el = OxmlElement("w:instrText")
                el.set(qn("xml:space"), "preserve")
                el.text = text
            r._r.append(el)
        r.font.size = Pt(9)

    @staticmethod
    def shade(cell, fill):
        tcPr = cell._tc.get_or_add_tcPr()
        shd = OxmlElement("w:shd")
        shd.set(qn("w:val"), "clear")
        shd.set(qn("w:color"), "auto")
        shd.set(qn("w:fill"), fill)
        tcPr.append(shd)

    @staticmethod
    def runs(p, text):
        for i, part in enumerate(text.split("**")):
            if part:
                p.add_run(part).bold = i % 2 == 1
        return p

    def p(self, text, *, italic=False, color=None, size=None, after=None, indent=None, align=None):
        par = self.runs(self.d.add_paragraph(), text)
        for r in par.runs:
            r.italic = italic or r.italic
            if color:
                r.font.color.rgb = color
            if size:
                r.font.size = Pt(size)
        if after is not None:
            par.paragraph_format.space_after = Pt(after)
        if indent:
            par.paragraph_format.left_indent = Cm(indent)
        if align:
            par.alignment = align
        return par

    def h(self, text, level=1):
        self.d.add_heading(text, level=level)

    def bullets(self, items):
        for it in items:
            self.runs(self.d.add_paragraph(style="List Bullet"), it).paragraph_format.space_after = Pt(3)

    def box(self, title, lines, fill="EEF3F9", title_color=None):
        t = self.d.add_table(rows=1, cols=1)
        t.style = "Table Grid"
        c = t.rows[0].cells[0]
        c.width = Cm(16.6)
        self.shade(c, fill)
        c.text = ""
        r = c.paragraphs[0].add_run(title)
        r.bold = True
        if title_color:
            r.font.color.rgb = title_color
        for line in lines:
            self.runs(c.add_paragraph(), line).paragraph_format.space_after = Pt(4)
        self.d.add_paragraph().paragraph_format.space_after = Pt(0)

    def table(self, header, rows, widths, size=10):
        t = self.d.add_table(rows=1, cols=len(header))
        t.style = "Table Grid"
        t.alignment = WD_TABLE_ALIGNMENT.CENTER
        for i, hd in enumerate(header):
            c = t.rows[0].cells[i]
            c.text = ""
            r = c.paragraphs[0].add_run(hd)
            r.bold = True
            r.font.size = Pt(size)
            r.font.color.rgb = RGBColor(0xFF, 0xFF, 0xFF)
            self.shade(c, "1F5FAD")
        for k, row in enumerate(rows):
            cells = t.add_row().cells
            for i, v in enumerate(row):
                cells[i].text = ""
                par = self.runs(cells[i].paragraphs[0], str(v))
                for r in par.runs:
                    r.font.size = Pt(size)
                    if i == 0:
                        r.bold = True
                if k % 2:
                    self.shade(cells[i], "EEF3F9")
        for row in t.rows:
            for i, w in enumerate(widths):
                row.cells[i].width = Cm(w)
        self.d.add_paragraph().paragraph_format.space_after = Pt(0)

    def page_break(self):
        self.d.add_paragraph().add_run().add_break(WD_BREAK.PAGE)

    def slide(self, n, title, minutes, what, script, key, nxt, extra=None):
        self.page_break()
        self.h(f"Diapositiva {n} · {title}", 1)
        self.p(f"Tiempo: **{minutes}**", color=MUTED, after=4)
        img = SLIDES / f"d{n:02d}.png"
        if img.exists():
            par = self.d.add_paragraph()
            par.alignment = WD_ALIGN_PARAGRAPH.CENTER
            par.add_run().add_picture(str(img), width=Cm(11))
        self.p("**Qué hay en la diapositiva:** " + what, after=8)
        if extra:
            self.box(extra[0], extra[1], fill="F3F6FA")
        self.h("Qué decir (léelo en voz alta)", 3)
        for line in script:
            par = self.p("«" + line + "»", indent=0.4)
            par.paragraph_format.space_after = Pt(7)
        self.box("Si te trabas, recuerda solo esto", [key], fill="FFF6DD")
        self.p("**Para pasar a la siguiente:** «" + nxt + "»", color=ACCENT)

    def qa(self, q, a):
        par = self.d.add_paragraph()
        par.paragraph_format.space_before = Pt(8)
        par.paragraph_format.space_after = Pt(2)
        par.paragraph_format.keep_with_next = True
        r = par.add_run("Pregunta: " + q)
        r.bold = True
        r.font.color.rgb = ACCENT
        lines = a if isinstance(a, list) else [a]
        for i, line in enumerate(lines):
            self.p(("**Respuesta:** " if i == 0 else "") + "«" + line + "»", indent=0.4)

    def cover(self, part, slides, minutes, mission):
        self.p("GUION DE EXPOSICIÓN", color=ACCENT, size=12, after=2)
        t = self.d.add_paragraph()
        r = t.add_run(f"Parte {part} de 2")
        r.bold = True
        r.font.size = Pt(28)
        r.font.color.rgb = INK
        self.p("Arquitectura híbrida RAG-CAG para chatbots de prospección comercial B2B", size=14, after=10)
        t = self.d.add_table(rows=0, cols=2)
        t.style = "Table Grid"
        for k, (a, b) in enumerate([("Expositor", "_______________________________"), ("Diapositivas", slides),
                                    ("Tiempo aproximado", minutes), ("Tu misión", mission)]):
            cells = t.add_row().cells
            for i, v in enumerate((a, b)):
                cells[i].text = ""
                par = self.runs(cells[i].paragraphs[0], v)
                for r in par.runs:
                    r.font.size = Pt(11)
                    if i == 0:
                        r.bold = True
                self.shade(cells[i], "EEF3F9" if i == 0 else "FFFFFF")
            cells[0].width, cells[1].width = Cm(4.0), Cm(12.6)
        self.d.add_paragraph()

    def save(self, path):
        self.d.save(path)
        print(path)


def concepts(doc, items):
    doc.h("Antes de empezar: lo que tienes que entender", 1)
    doc.p("No necesitas saber todo el artículo. Para tu parte basta con entender estas ideas. Léelas dos veces "
          "antes de ensayar.", italic=True, color=MUTED)
    for title, text in items:
        doc.box(title, [text], fill="EEF3F9")


def how_to(doc):
    doc.h("Cómo usar este guion", 2)
    doc.bullets([
        "Cada diapositiva tiene el **texto para decir**. No hace falta memorizarlo palabra por palabra: léelo en voz alta "
        "tres veces y luego dilo con tus palabras.",
        "El recuadro amarillo es **la idea mínima** de cada diapositiva. Si te pones nervioso, di solo eso y avanza.",
        "Habla al tribunal, no a la pantalla. Señala la diapositiva solo cuando menciones un número.",
        "Ensayen juntos el **cambio de expositor** (final de la diapositiva 6): es el momento que más se nota.",
    ])


# =====================================================================  PARTE 1
d1 = Doc()
d1.cover("1", "1 a 6: presentación, agenda, problema, objetivos, justificación y alcance, método",
         "7 a 8 minutos",
         "Que el tribunal entienda **qué problema resolvemos**, **qué nos propusimos medir** y **cómo lo hicimos**. "
         "No tienes que explicar resultados: eso lo hace tu compañero.")
how_to(d1)
concepts(d1, [
    ("Prospección B2B",
     "Es el trabajo que hace un vendedor antes de contactar a una empresa: investigarla (a qué se dedica, cuántos "
     "empleados tiene, qué tecnología usa, si hay señales de que necesite algo) para decidir si vale la pena "
     "llamarla. B2B significa empresa que le vende a otra empresa."),
    ("Chatbot con LLM",
     "Un LLM es un modelo de lenguaje, como ChatGPT. Responde con fluidez, pero no sabe datos recientes de una "
     "empresa ni dice de dónde sacó lo que afirma. Por eso, solo, no sirve para recomendar a qué cliente llamar."),
    ("RAG (búsqueda)",
     "Antes de responder, el sistema **busca** en una base de documentos los textos más parecidos a la pregunta y se "
     "los entrega al modelo. Así responde con datos reales y puede citar la fuente. Problema: busca siempre, incluso "
     "cuando no hace falta."),
    ("CAG (conocimiento precargado)",
     "El conocimiento que casi no cambia (los productos, el perfil del cliente ideal, las reglas para calificar) se "
     "**carga entero desde el inicio**, sin buscar. Es rápido de usar, pero si se carga demasiado ocupa mucho espacio "
     "y cuesta más."),
    ("Nuestra idea (RAG-CAG)",
     "Combinar las dos: lo estable va precargado (CAG) y lo que cambia (datos de cada empresa) se busca **solo cuando "
     "la pregunta lo necesita** (RAG). Un componente llamado **enrutador** decide si hay que buscar o no."),
    ("Analogía para explicarlo",
     "Un vendedor tiene el manual de la empresa abierto sobre el escritorio (CAG). Solo se levanta a buscar la ficha "
     "de un cliente en el archivo (RAG) cuando la pregunta es sobre ese cliente."),
    ("Las tres configuraciones que comparamos",
     "**LLM** solo, sin información. **RAG**, que busca siempre. **RAG-CAG**, nuestra propuesta. Las tres usan el mismo "
     "modelo y las mismas reglas: lo único que cambia es cómo consiguen la información."),
])

d1.slide(1, "Presentación", "30 segundos",
         "El título del trabajo, los nombres de los autores y un esquema: RAG (información dinámica) y CAG "
         "(conocimiento estable) alimentan al chatbot de prospección.",
         ["Buenos días, señores miembros del tribunal. Somos Cristhian Alcívar y Edison Morocho, y vamos a presentar "
          "nuestro trabajo de titulación: Arquitectura híbrida RAG-CAG para chatbots de prospección comercial B2B.",
          "En pocas palabras, construimos y evaluamos un asistente para equipos de ventas que sabe cuándo tiene que "
          "buscar información y cuándo ya la tiene, y que siempre muestra de dónde sacó cada dato. Como ven en el "
          "esquema, combina dos fuentes: la información que cambia, que se busca con RAG, y el conocimiento estable, "
          "que se mantiene precargado con CAG."],
         "Un asistente de ventas que sabe cuándo buscar y cuándo ya tiene la información, y que siempre muestra la fuente.",
         "Esta es la ruta que seguiremos.")

d1.slide(2, "Agenda", "20 segundos",
         "Los seis puntos de la exposición.",
         ["Primero presentaré el problema, los objetivos, la justificación y el método que seguimos. Luego mi "
          "compañero explicará cómo construimos la propuesta, los resultados, las conclusiones y las recomendaciones."],
         "Yo explico el problema y el método; mi compañero, la propuesta y los resultados.",
         "Empecemos por el problema.")

d1.slide(3, "Introducción del problema", "1 minuto y 30 segundos",
         "A la izquierda, el contexto: la prospección mezcla información estable y cambiante. A la derecha, el "
         "problema: ni un LLM solo, ni RAG solo, ni CAG solo lo resuelven bien. Abajo, el dato del 28 % y el reto.",
         ["Antes de contactar a una empresa, un vendedor tiene que investigarla: revisar el CRM, su sitio web, "
          "noticias, perfiles profesionales y documentos internos. En Ecuador esto es especialmente pesado: el "
          "Registro Estadístico de Empresas 2024 del INEC cuenta más de un millón de empresas activas.",
          "Esa información es de dos tipos. Una parte es estable: los productos que vendemos, las reglas para "
          "calificar a un cliente y las políticas comerciales. Otra parte cambia rápido: noticias, vacantes, cambios "
          "de ejecutivos o señales de compra.",
          "Aquí está el problema. Un modelo de lenguaje solo responde con fluidez, pero no garantiza que el dato "
          "esté actualizado ni dice de dónde salió. RAG sí busca información, pero busca siempre, incluso cuando la "
          "pregunta es sobre una regla fija. Y CAG evita búsquedas, pero si se precarga demasiado aumenta el tamaño "
          "del contexto y el costo.",
          "Esto importa porque, según Salesforce, los vendedores dedican solo cerca del 28 % de su tiempo a vender. "
          "El resto se va en preparación y tareas relacionadas. El reto, entonces, es responder con fuentes "
          "verificables y con criterios de priorización que todo el equipo comparta."],
         "La información de ventas es en parte fija y en parte cambiante; ninguna técnica sola maneja bien las dos.",
         "Con este problema en mente, nos planteamos los siguientes objetivos.",
         extra=("Si te preguntan de dónde salen las cifras", [
             "Empresas en Ecuador: INEC, Registro Estadístico de Empresas 2024, con 1.073.524 empresas con actividad "
             "económica (referencia [42] del artículo).",
             "El 28 %: informe State of Sales de Salesforce (referencia [1]). No es un dato de Ecuador; lo usamos para "
             "dimensionar el costo de oportunidad."]))

d1.slide(4, "Objetivos", "1 minuto y 15 segundos",
         "El objetivo general, los cuatro objetivos específicos y, abajo en amarillo, la pregunta de investigación.",
         ["Nuestro objetivo general fue desarrollar y evaluar una arquitectura híbrida RAG-CAG que separe el "
          "conocimiento estable de la información dinámica en un chatbot de prospección, manteniendo la trazabilidad "
          "de las fuentes, y comparar su desempeño frente a un LLM solo y frente a RAG.",
          "Para lograrlo nos propusimos cuatro cosas: diseñar cómo se clasifica una pregunta en estable, dinámica o "
          "mixta; implementar el prototipo; comparar calidad, cobertura, tiempos, costo y errores entre las tres "
          "configuraciones; y complementar la evaluación técnica con la opinión de especialistas.",
          "La pregunta de investigación tiene dos metas medibles. La primera: que el sistema encuentre al menos el "
          "85 % de las fuentes que debía usar para responder. La segunda: que haga al menos un 30 % menos de "
          "búsquedas que RAG. Y todo eso sin que empeore la calidad de las respuestas, medida con dos indicadores "
          "llamados Faithfulness y Answer Relevancy."],
         "Dos metas: encontrar al menos el 85 % de las fuentes y buscar al menos un 30 % menos que RAG, sin bajar la calidad.",
         "¿Por qué vale la pena hacer esto y hasta dónde llega el estudio?",
         extra=("Qué significan los dos indicadores de calidad", [
             "**Faithfulness (fidelidad):** si lo que dice la respuesta está respaldado por los documentos que recibió el "
             "modelo. Mide si inventa.",
             "**Answer Relevancy (relevancia):** si la respuesta contesta realmente lo que se preguntó."]))

d1.slide(5, "Justificación y alcance", "1 minuto y 15 segundos",
         "A la izquierda, por qué es útil el trabajo. A la derecha, sus límites. Abajo, las cuatro cifras del "
         "experimento: 59 documentos, 147 fragmentos, 45 consultas y 405 ejecuciones.",
         ["El trabajo se justifica por tres razones. Reduce la búsqueda repetitiva que hace el vendedor antes de que "
          "exista una oportunidad. Permite justificar una recomendación comercial con fuentes y señales concretas. Y "
          "mide algo que normalmente no se mide junto: el equilibrio entre cuánta información se cubre, qué tan "
          "precisa es y cuánto cuesta.",
          "En cuanto al alcance, es un caso delimitado: prospección B2B sobre 15 cuentas reales y un conjunto de "
          "documentos controlado. Comparamos tres configuraciones con el mismo modelo y los mismos parámetros. Y "
          "durante las pruebas no contactamos a ninguna empresa: usamos información pública, como los registros de "
          "la Superintendencia de Compañías.",
          "Las cifras de abajo resumen el experimento. Indexamos 59 documentos, divididos en 147 fragmentos. Hicimos "
          "45 preguntas: 15 sobre conocimiento estable, 15 sobre datos de empresas y 15 mixtas. Cada pregunta se "
          "ejecutó en las tres configuraciones y tres veces cada una. Por eso son 45 por 3 por 3: 405 ejecuciones."],
         "45 preguntas × 3 configuraciones × 3 repeticiones = 405 ejecuciones, sobre 59 documentos reales.",
         "Veamos ahora cómo diseñamos el proceso de investigación.",
         extra=("Qué es cada cifra", [
             "**59 documentos:** 12 estables (reglas, productos, perfil de cliente ideal) y 47 dinámicos (15 fichas de "
             "cuentas investigadas, 6 evidencias web y 26 registros oficiales).",
             "**147 fragmentos (chunks):** los documentos se cortan en trozos pequeños para poder buscarlos.",
             "**45 consultas:** 15 estables, 15 dinámicas y 15 mixtas.",
             "**405 ejecuciones:** 45 × 3 × 3. Se corrieron el 11 de agosto de 2026."]))

d1.slide(6, "Proceso investigativo metodológico", "1 minuto y 45 segundos",
         "El tipo de investigación, el flujo de cinco pasos (SALSA, DSRM, prototipo, experimento, análisis), los tres "
         "parámetros que se mantuvieron fijos y la unidad de análisis.",
         ["La investigación tuvo un enfoque mixto: la parte cuantitativa son las métricas y pruebas estadísticas, y "
          "la cualitativa es la valoración de especialistas. Es aplicada, porque resuelve un problema concreto, y "
          "comparativa, porque contrasta tres configuraciones.",
          "Seguimos cinco pasos, que son los recuadros del centro. Primero, la revisión de literatura con el método "
          "SALSA: búsqueda, evaluación, síntesis y análisis de 32 artículos recientes. Segundo, el diseño con DSRM, "
          "una metodología de ciencia del diseño para construir y evaluar un artefacto tecnológico. Tercero, el "
          "prototipo, construido en Python con FastAPI y LangGraph. Cuarto, el experimento con las tres "
          "configuraciones. Y quinto, el análisis con RAGAS, una herramienta estándar para evaluar este tipo de "
          "sistemas, y con pruebas estadísticas.",
          "Para que la comparación fuera justa mantuvimos todo igual, como muestran los recuadros de arriba: el mismo "
          "modelo, gpt-4o-mini; la misma cantidad de fragmentos recuperados, cuatro; y temperatura cero, que hace que "
          "el modelo responda de la forma más estable posible. Lo único que cambia entre configuraciones es cómo "
          "accede al conocimiento.",
          "La unidad de análisis es cada respuesta a una consulta de prospección.",
          "Con esto les dejo con mi compañero, que les explicará cómo funciona la propuesta y qué resultados obtuvimos."],
         "Revisamos literatura (SALSA), construimos con DSRM y comparamos tres configuraciones con todo igual excepto el acceso al conocimiento.",
         "(Cambio de expositor) Con esto les dejo con mi compañero, que les explicará la propuesta y los resultados.",
         extra=("Palabras que debes poder explicar", [
             "**SALSA:** Search, AppraisaL, Synthesis, Analysis. Una forma ordenada de hacer la revisión bibliográfica.",
             "**DSRM:** Design Science Research Methodology. Pasos: identificar el problema, definir objetivos, diseñar, "
             "demostrar, evaluar y comunicar.",
             "**RAGAS:** librería que puntúa de 0 a 1 la calidad de respuestas de sistemas con búsqueda.",
             "**Pruebas no paramétricas:** pruebas estadísticas que no suponen que los datos tengan forma de campana. "
             "Usamos Friedman y Wilcoxon porque nuestros datos no cumplían esa forma.",
             "**top k = 4:** en cada búsqueda se entregan al modelo los 4 fragmentos más parecidos a la pregunta."]))

d1.page_break()
d1.h("Preguntas que te pueden hacer sobre tu parte", 1)
d1.p("Respuestas cortas. Primero la idea, luego el dato. Si la pregunta es sobre resultados, puedes decir: «Eso lo "
     "detalla mi compañero» y cederle la palabra.", italic=True, color=MUTED)
d1.qa("¿Por qué eligieron la prospección B2B?",
      "Porque es una tarea donde se mezclan siempre información fija y cambiante, y donde una mala recomendación "
      "hace perder tiempo comercial. Es un caso ideal para probar cuándo conviene buscar y cuándo no.")
d1.qa("¿Por qué dicen que es un enfoque mixto?",
      "Porque combina datos numéricos, que son las métricas y las pruebas estadísticas, con la valoración de "
      "especialistas mediante una rúbrica. La parte de especialistas está en curso y complementa a la técnica.")
d1.qa("¿Por qué usaron DSRM?",
      "Porque nuestro resultado principal es un artefacto, un prototipo, y DSRM es la metodología pensada para "
      "diseñar, demostrar y evaluar artefactos de forma rigurosa.")
d1.qa("¿Por qué solo 45 preguntas?",
      "Porque no buscábamos representar a todas las empresas, sino cubrir las tres rutas del sistema: preguntas "
      "estables, dinámicas y mixtas, 15 de cada una. Con tres repeticiones y tres configuraciones son 405 ejecuciones.")
d1.qa("Si la temperatura es cero, ¿para qué repetir tres veces?",
      "Porque aun con temperatura cero el modelo no responde siempre exactamente igual. Por ejemplo, con RAG solo "
      "18 de las 45 preguntas dieron la misma respuesta en las tres repeticiones. Repetir permite medir esa "
      "variación y también la variación de los tiempos.")
d1.qa("¿Los datos son reales?",
      "Sí. Las fichas de empresas vienen de los datos abiertos de la Superintendencia de Compañías. No usamos "
      "empresas ni cifras inventadas, y no contactamos a ninguna empresa durante las pruebas.")
d1.qa("¿Por qué gpt-4o-mini?",
      "Por su bajo costo, porque permite reutilizar contexto en caché y porque fijamos una versión exacta para "
      "poder repetir el experimento. Usar un solo modelo es una limitación que reconocemos.")
d1.qa("¿Qué es un fragmento o chunk?",
      "Un trozo de documento. Los documentos se cortan en partes pequeñas para que la búsqueda encuentre "
      "exactamente la parte que responde a la pregunta.")

d1.h("Cifras de tu parte", 1)
d1.table(["Dato", "Valor"], [
    ["Empresas activas en Ecuador", "1.073.524 (INEC, REEM 2024)"],
    ["Tiempo que los vendedores dedican a vender", "~28 % (Salesforce)"],
    ["Documentos / fragmentos", "59 documentos (12 estables + 47 dinámicos) / 147 fragmentos"],
    ["Consultas", "45 (15 estables, 15 dinámicas, 15 mixtas)"],
    ["Ejecuciones", "405 = 45 × 3 configuraciones × 3 repeticiones"],
    ["Fecha de las pruebas", "11 de agosto de 2026"],
    ["Artículos revisados", "32 (método SALSA)"],
    ["Modelo y parámetros fijos", "gpt-4o-mini · temperatura 0 · top k = 4 · sin reranker"],
    ["Metas de la pregunta", "recall de fuentes ≥ 0,85 · al menos 30 % menos búsquedas"],
], [6.2, 10.4], size=10.5)
d1.save(HERE / "Guion_Parte1_Problema_y_Metodo.docx")

# =====================================================================  PARTE 2
d2 = Doc()
d2.cover("2", "7 a 12: propuesta, resultados, conclusiones, recomendaciones, preguntas y cierre",
         "8 a 9 minutos",
         "Explicar **cómo funciona la arquitectura**, **qué resultados obtuvimos** y **qué concluimos**, con honestidad: "
         "RAG-CAG no gana en todo, y eso es parte del aporte.")
how_to(d2)
concepts(d2, [
    ("Lo que ya explicó tu compañero",
     "El problema (información fija y cambiante mezclada), los objetivos, las dos metas (85 % de fuentes y 30 % "
     "menos búsquedas) y que se compararon tres configuraciones con todo igual: LLM solo, RAG y RAG-CAG."),
    ("Enrutador (router)",
     "Es una pregunta corta que el sistema le hace al modelo antes de responder: «¿esta pregunta necesita datos de "
     "una empresa concreta?». Si responde SÍ, se busca; si responde NO, se contesta solo con el conocimiento precargado."),
    ("Context Precision (precisión del contexto)",
     "De todo lo que se le entregó al modelo, qué parte era realmente útil. Si le das 12 documentos y solo usa 1, "
     "la precisión baja. **Aquí RAG gana.**"),
    ("Context Recall (cobertura del contexto)",
     "Si en lo que se le entregó al modelo estaba toda la información necesaria para responder bien. **Aquí gana "
     "RAG-CAG.**"),
    ("Recall de fuentes esperadas",
     "De las fuentes que debía usar cada respuesta, cuántas tuvo disponibles. Es la primera meta de la pregunta (≥ 0,85)."),
    ("Tokens",
     "Las unidades de texto que procesa el modelo. Más tokens significa más texto leído, más tiempo y más costo."),
    ("La idea central de tus resultados",
     "RAG-CAG **cubre más** y **busca menos**, pero **entrega más texto innecesario**, gasta más tokens y tarda un poco "
     "más. No hay un ganador absoluto: hay un compromiso, y el trabajo lo mide con datos."),
])

d2.slide(7, "Desarrollo de la propuesta", "2 minutos",
         "El diagrama de la arquitectura, de izquierda a derecha: fuentes, ingesta, clasificador, dos caminos (CAG arriba, "
         "RAG abajo), control de evidencia y salida. Abajo, tres ideas clave.",
         ["Gracias. Les explico cómo funciona la propuesta, siguiendo el diagrama de izquierda a derecha.",
          "Todo empieza en las fuentes: el CRM, la web y los documentos de la empresa. En la ingesta, cada documento "
          "se limpia y se le agregan datos de control: de qué empresa es, de qué fuente viene, su fecha, su versión y "
          "quién puede verlo.",
          "Luego viene la pieza central, el clasificador o enrutador. Ante cada pregunta decide si es estable, "
          "dinámica o mixta. Si la pregunta se responde con reglas o productos, toma el camino de arriba, CAG, donde "
          "ese conocimiento ya está precargado y versionado, sin buscar nada. Si necesita datos de una empresa, toma "
          "también el camino de abajo, RAG, que hace una búsqueda vectorial solo en el contenido dinámico.",
          "Antes de responder pasa por el control de evidencia, que revisa la fecha del dato, que corresponda a la "
          "empresa correcta y que haya información suficiente. Si no la hay, el sistema se abstiene en lugar de "
          "inventar. Al final, la salida entrega la recomendación con sus fuentes y la siguiente acción sugerida.",
          "Las tres ideas de abajo resumen la propuesta: el enrutador evita búsquedas innecesarias; el puntaje "
          "comercial combina cinco criterios, que son el encaje con el cliente ideal, las señales de intención, la "
          "madurez digital, la calidad de la evidencia y su actualidad; y la salida siempre conserva la trazabilidad."],
         "Lo estable va precargado (CAG), lo cambiante se busca solo si hace falta (RAG), y el enrutador decide.",
         "Veamos ahora qué pasó cuando lo pusimos a prueba.",
         extra=("El diagrama, recuadro por recuadro", [
             "**Fuentes:** de dónde viene la información (CRM, web, documentos).",
             "**Ingesta + metadata + permisos:** se guarda cada documento con empresa, fuente, fecha, versión y nivel de acceso.",
             "**Clasificador:** decide si la pregunta es estable, dinámica o mixta. En el experimento es una llamada al "
             "modelo que responde SÍ o NO a «¿hacen falta datos dinámicos?».",
             "**CAG:** los 12 documentos estables, siempre cargados.",
             "**RAG:** búsqueda en la base vectorial (PostgreSQL con pgvector) sobre los 47 documentos dinámicos.",
             "**Control de evidencia:** revisa fecha, entidad y cobertura antes de responder.",
             "**Salida:** recomendación + fuentes + siguiente acción.",
             "**Fórmula del puntaje:** S = 100 × (0,30·ICP + 0,25·INT + 0,15·MAD + 0,15·EVI + 0,15·REC). Los pesos son "
             "provisionales y los revisarán los especialistas."]))

d2.slide(8, "Resultados principales", "2 minutos y 30 segundos",
         "Arriba, cinco cifras. Abajo a la izquierda, un gráfico con la precisión, la cobertura y el recall de fuentes "
         "de RAG (azul) y RAG-CAG (naranja). Abajo a la derecha, la latencia, los tokens y el porcentaje de búsquedas.",
         ["Estos son los resultados de las 405 ejecuciones. Empiezo por las dos metas de la pregunta de investigación.",
          "La primera meta era encontrar al menos el 85 % de las fuentes necesarias: RAG-CAG llegó a 0,933, es decir, "
          "un 93 %; RAG se quedó en 79 %. La segunda meta era reducir las búsquedas al menos un 30 %: RAG-CAG buscó en "
          "84 de las 135 ejecuciones, mientras RAG buscó en todas. Es una reducción del 37,8 %. Las dos metas se cumplen.",
          "En el gráfico de la izquierda se ve el compromiso. La cobertura del contexto, Context Recall, sube con "
          "RAG-CAG: 0,860 frente a 0,755. Pero la precisión, Context Precision, baja: 0,418 frente a 0,782. ¿Por qué? "
          "Porque RAG-CAG siempre le entrega al modelo los 12 documentos estables, aunque la pregunta solo use uno. "
          "Tiene más información disponible, pero también más texto que no hacía falta.",
          "Lo importante es que eso no empeoró las respuestas: en fidelidad y relevancia no hubo diferencias "
          "estadísticamente significativas entre RAG y RAG-CAG.",
          "En el gráfico de la derecha está el costo de esa cobertura. RAG-CAG procesa más tokens, unos 3.900 por "
          "consulta frente a 1.100, y tarda un poco más: 2,5 segundos frente a 2,1. Y aunque su búsqueda es más rápida, "
          "el enrutador agrega una llamada extra de medio segundo. El costo por consulta sigue siendo muy bajo, "
          "0,000383 dólares, aunque es el doble que con RAG.",
          "La lectura clave está abajo: RAG-CAG mejora la cobertura y reduce búsquedas, pero aumenta tokens, costo y "
          "latencia total."],
         "Se cumplen las dos metas (93 % de fuentes y 37,8 % menos búsquedas); a cambio, menos precisión y más tokens.",
         "¿Qué concluimos de todo esto?",
         extra=("Las cinco cifras de arriba, explicadas", [
             "**37,8 %:** cuántas búsquedas menos hizo RAG-CAG frente a RAG (meta: al menos 30 %).",
             "**0,933:** recall de fuentes esperadas de RAG-CAG (meta: al menos 0,85). RAG: 0,793.",
             "**0,860:** Context Recall de RAG-CAG. RAG: 0,755. Gana RAG-CAG.",
             "**0,418:** Context Precision de RAG-CAG. RAG: 0,782. Gana RAG. Por eso va en naranja.",
             "**$0,000383:** costo promedio por consulta de RAG-CAG. RAG: $0,000194.",
             "Otros datos que puedes usar: fidelidad 0,819 (RAG-CAG) frente a 0,851 (RAG), sin diferencia significativa; "
             "ejecuciones con algún error: 37 % frente a 47 %; alucinaciones: 1,5 % frente a 5,9 %."]))

d2.slide(9, "Conclusiones", "1 minuto y 30 segundos",
         "Cinco conclusiones a la izquierda; a la derecha, tres recuadros (RAG-CAG, RAG, trade-off); abajo, la "
         "conclusión que defendemos.",
         ["Concluimos cinco cosas.",
          "Primero, la arquitectura RAG-CAG cumplió los dos criterios que nos propusimos: más del 85 % de las fuentes "
          "y más del 30 % de reducción en búsquedas.",
          "Segundo, RAG-CAG dio mayor cobertura de fuentes y menos fallos por falta de evidencia. Por ejemplo, las "
          "alucinaciones bajaron de 5,9 % a 1,5 %.",
          "Tercero, RAG mantuvo mejor precisión de contexto, lo que confirma que tener más contexto no siempre "
          "significa tener un contexto más limpio.",
          "Cuarto, no hubo diferencias significativas entre ambos en fidelidad ni en relevancia de las respuestas.",
          "Y quinto, el aporte principal no es demostrar que una arquitectura es superior, sino medir con datos el "
          "equilibrio entre cobertura, precisión, costo y trazabilidad. Como dicen los recuadros de la derecha: no hay "
          "un ganador universal.",
          "Nuestra conclusión es que RAG-CAG es valioso cuando la prioridad es la cobertura y la trazabilidad, y que "
          "RAG puede ser preferible cuando pesan más la precisión, los tokens y el costo."],
         "Cumplimos las metas, pero no hay un ganador absoluto: RAG-CAG cubre más, RAG es más preciso y barato.",
         "Con base en esto, recomendamos lo siguiente.")

d2.slide(10, "Recomendaciones", "1 minuto",
         "Seis recomendaciones a la izquierda; a la derecha, cuándo preferir RAG-CAG y cuándo RAG; abajo, el siguiente paso.",
         ["Recomendamos, primero, hacer una segunda ronda de pruebas de priorización con un puntaje obligatorio de 0 a "
          "100 y bandas A, B, C o D, porque en la primera ronda el modelo podía responder «no aplica» y la muestra "
          "quedó muy pequeña. Segundo, completar la validación con especialistas y calcular el coeficiente V de Aiken.",
          "Para mejorar la precisión: dividir el bloque CAG por producto o segmento, para cargar solo lo pertinente; "
          "y evaluar un reranker, que reordena los resultados de la búsqueda. También conviene definir fechas de "
          "vigencia para cada fuente, para forzar una búsqueda cuando un dato envejece, y repetir el estudio con más "
          "documentos antes de generalizar.",
          "Como guía práctica, a la derecha: conviene RAG-CAG cuando se necesita máxima cobertura y trazabilidad; "
          "conviene RAG cuando el contexto debe ser preciso, el costo es crítico o la información cambia con mucha "
          "frecuencia. El siguiente paso es optimizar la carga selectiva del conocimiento estable."],
         "Siguiente paso: cargar solo el conocimiento estable que la pregunta necesita.",
         "Con esto terminamos la exposición.")

d2.slide(11, "Preguntas", "lo que dure",
         "Diapositiva de preguntas.",
         ["Muchas gracias por su atención. Quedamos atentos a sus preguntas."],
         "Escucha la pregunta completa, agradece y responde corto: primero la idea, luego el dato.",
         "(Al terminar las preguntas) Muchas gracias.",
         extra=("Cómo repartirse las preguntas", [
             "Preguntas sobre el problema, los objetivos, el método, SALSA, DSRM o los datos: responde tu compañero (Parte 1).",
             "Preguntas sobre la arquitectura, el enrutador, los resultados, la estadística o las mejoras: respondes tú (Parte 2).",
             "Si uno no sabe, puede decir: «Mi compañero lo puede complementar». Está bien no saberlo todo; no inventen "
             "cifras."]))

d2.slide(12, "Cierre", "10 segundos",
         "Agradecimiento con el título en inglés y el logo de la universidad.",
         ["Agradecemos a nuestros tutores, el MSc. Pablo Recalde y el PhD. Paúl Baldeón, y al tribunal por su tiempo. "
          "Muchas gracias."],
         "Agradecer a tutores y tribunal.",
         "Fin.")

d2.page_break()
d2.h("Preguntas que te pueden hacer sobre tu parte", 1)
d2.p("Respuestas cortas para decir en voz alta. Las dos primeras son las más delicadas: practícalas.", italic=True, color=MUTED)
d2.qa("El 0,933 de recall de fuentes, ¿no está favorecido porque los documentos estables siempre están cargados?",
      ["Sí, y lo reconocemos. La ventaja viene de tener siempre disponible el conocimiento estable, que es "
       "precisamente la idea de CAG. Si contamos solo las fuentes dinámicas, RAG-CAG queda algo por debajo: 0,771 "
       "frente a 0,829 de RAG. Eso pasa porque en 9 preguntas mixtas el enrutador decidió no buscar y se equivocó. "
       "Es el error que identificamos como prioridad de mejora."])
d2.qa("Ustedes dicen «calidad comparable». ¿Demostraron que es igual?",
      "No demostramos que sea igual. Mostramos que no hay una diferencia estadísticamente significativa: en fidelidad "
      "0,819 frente a 0,851, con p = 0,511, y en relevancia 0,532 frente a 0,508, con p = 0,765. Demostrar "
      "equivalencia necesitaría otra prueba y una muestra más grande; lo dejamos como trabajo futuro.")
d2.qa("Si RAG-CAG busca menos, ¿por qué tarda más?",
      "Por el enrutador. Cada pregunta hace primero una llamada corta al modelo para decidir si busca, y esa llamada "
      "tarda en promedio 526 milisegundos. La búsqueda sí es más rápida, ahorra 187 milisegundos, pero no alcanza a "
      "compensar. En total RAG-CAG tarda unos 368 milisegundos más que RAG.")
d2.qa("¿Por qué la precisión de contexto es tan baja (0,418)?",
      "Porque siempre se cargan los 12 documentos estables, aunque la pregunta use solo uno o dos. Esos documentos "
      "cuentan como texto no pertinente. La solución que proponemos es cargar solo el subconjunto que la pregunta necesita.")
d2.qa("¿Por qué el LLM solo sacó cero?",
      "Porque le pedimos responder solo con evidencia y abstenerse si no la tenía. Sin acceso a los documentos, se "
      "abstuvo en las 135 ejecuciones, que es lo correcto. El cero no dice que el modelo sea malo; dice que sin "
      "información externa no puede dar una respuesta verificable.")
d2.qa("¿Cómo decide el enrutador?",
      "Es una llamada al mismo modelo con una pregunta de sí o no: si hacen falta datos de una empresa concreta. "
      "Acertó en el 93 % de las preguntas estables, en el 100 % de las dinámicas y en el 80 % de las mixtas, y tomó "
      "la misma decisión en las tres repeticiones.")
d2.qa("¿Por qué no funcionó la priorización?",
      "Porque la instrucción permitía responder «no aplica» cuando la pregunta no pedía priorizar, y el 69,7 % de las "
      "respuestas lo hizo. Quedaron solo 10 casos, muy pocos para concluir. Fue un problema del instrumento, no del "
      "sistema, y ya reformulamos las preguntas para una segunda ronda.")
d2.qa("Faltan métricas en 88 ejecuciones. ¿Eso afecta?",
      "Se agotó la cuota del servicio que calculaba esas métricas. No inventamos valores para rellenar: por eso cada "
      "métrica tiene entre 89 y 102 casos. Las demás medidas, como tiempos, tokens, costo, fuentes y errores, están "
      "completas para las 405 ejecuciones.")
d2.qa("¿El evaluador no es el mismo modelo que responde?",
      "Sí, es de la misma familia, y puede haber un sesgo. Lo reconocemos como limitación; la forma de controlarlo es "
      "repetir la evaluación con otro modelo y revisar una muestra a mano.")
d2.qa("¿Cuánto costaría en producción?",
      "Muy poco en valor absoluto: unas diez mil consultas costarían cerca de 3,8 dólares con RAG-CAG y 1,9 con RAG. "
      "Lo relevante es que la relación es del doble.")
d2.qa("¿Dónde está la validación con especialistas?",
      "Está en curso. Tenemos el instrumento listo, con siete criterios en escala de 1 a 5, pero todavía no hemos "
      "recibido evaluaciones, así que no reportamos valores. Se resumirá con el coeficiente V de Aiken.")
d2.qa("¿Qué harían primero para mejorarlo?",
      "Hacer el enrutador más barato, por ejemplo con reglas o con un clasificador ligero en lugar de una llamada al "
      "modelo, y cargar solo el conocimiento estable que la pregunta necesita. Eso atacaría a la vez la latencia y la "
      "precisión.")

d2.h("Cifras de tu parte", 1)
d2.table(["Dato", "RAG", "RAG-CAG"], [
    ["Recall de fuentes esperadas (meta ≥ 0,85)", "0,793", "0,933"],
    ["Búsquedas ejecutadas", "135 de 135 (100 %)", "84 de 135 (62,2 %) → 37,8 % menos"],
    ["Context Recall (cobertura)", "0,755", "0,860"],
    ["Context Precision (precisión)", "0,782", "0,418"],
    ["Faithfulness (fidelidad)", "0,851", "0,819 (sin diferencia, p = 0,511)"],
    ["Answer Relevancy (relevancia)", "0,508", "0,532 (sin diferencia, p = 0,765)"],
    ["Latencia media", "2,10 s", "2,46 s (enrutador 0,53 s)"],
    ["Tokens por consulta", "1.086", "3.910 (88 % desde caché)"],
    ["Costo por consulta", "$0,000194", "$0,000383"],
    ["Ejecuciones con algún error", "47,4 %", "37,0 %"],
    ["Alucinaciones", "5,9 %", "1,5 %"],
    ["Información desactualizada", "0 %", "3,0 %"],
    ["Enrutador: aciertos", "—", "93 % estables · 100 % dinámicas · 80 % mixtas"],
], [6.0, 4.4, 6.2], size=10)
d2.p("Frase de cierre si te quedas en blanco: «RAG-CAG cumple las dos metas y no pierde calidad de forma "
     "significativa; paga esa cobertura con precisión, tokens y tiempo. El valor del trabajo es haber medido ese "
     "equilibrio con datos reales.»", italic=True)
d2.save(HERE / "Guion_Parte2_Propuesta_y_Resultados.docx")
