# 07_validation — validación con especialistas

Cuatro carpetas, una por etapa del ciclo. El flujo va de A a C; D queda aparte.

```
A_para_enviar/   →   B_recibidos/   →   C_resultados_reales/

D_demostracion/  (juego de ejemplo, no entra en el flujo)
```

Están separadas por una razón concreta: así un dato sintético no puede acabar
donde se leen los resultados del artículo.

---

## A_para_enviar — lo que sale hacia el especialista

| Archivo | Qué es |
|---|---|
| `instrumentos/Instrumento_Validacion_RAG_CAG_E1..E7.docx` | El instrumento en blanco, uno por especialista. Los puntajes son listas desplegables de 1 a 5 |
| `Guia_para_el_especialista.docx` | Cómo completarlo y firmarlo. Va aparte del instrumento a propósito |
| `Carta_de_invitacion.docx` | Texto para pedir la participación. Los `[huecos]` los completas tú |
| `valoracion_por_correo.md` | Alternativa sin Word: responde por correo con 7 números |
| `especialistas.csv` | Rellena aquí los datos de tus especialistas y regenera; los instrumentos salen prellenados |
| `specialist_validation_template.xlsx` / `.csv` | Plantilla para transcribir valoraciones a mano |

Envía a cada especialista: **su instrumento + la guía**.

## B_recibidos — lo que vuelve

Deja aquí los `.docx` devueltos, tal cual llegaron. También las evidencias
(hoja de vida, correo de aceptación) que adjunte cada uno.

## C_resultados_reales — lo calculado con datos reales

Aquí aparece `specialist_validation_results.csv` cuando se ejecuta el cálculo,
y `specialist_profiles.csv` con el perfil del panel. **Hoy está vacía**: no se
ha recibido ningún instrumento real.

## D_demostracion — el juego de ejemplo

Cinco escenarios completos con valoraciones sintéticas, para mostrar la etapa
funcionando sin esperar a nadie:

| Escenario | n | Media | DE | V de Aiken | IC 95 % |
|---|---|---|---|---|---|
| `favorable` | 7 | 4,53 | 0,58 | 0,8827 | 0,838–0,930 |
| `moderado` | 7 | 4,12 | 0,48 | 0,7806 | 0,725–0,841 |
| `critico` | 7 | 3,10 | 0,71 | 0,5255 | 0,460–0,600 |
| `dividido` | 7 | 3,67 | 1,20 | 0,6684 | 0,606–0,738 |
| `minimo` | 5 | 4,20 | 0,63 | 0,8000 | 0,736–0,870 |

`DEMO_comparativa_escenarios.csv` los reúne. Cada carpeta trae sus instrumentos
`.docx`, su `_v_aiken.csv` y su `_panel.csv`.

Todo lo de aquí va marcado como demostración: sello en la portada, prefijo
`DEMO_`, columna `ORIGEN` en los CSV, correos `.invalid` y celda de firma que
indica que no aplica.

---

## Comandos

Desde `research_evaluation/`:

```powershell
.\.venv\Scripts\python.exe -m harness.build_specialist_docx --lugar "Quito, Ecuador"
```

```powershell
.\.venv\Scripts\python.exe -m harness.build_specialist_guide
```

```powershell
.\.venv\Scripts\python.exe -m harness.ingest_specialist_docx 07_validation\B_recibidos\*.docx
```

```powershell
.\.venv\Scripts\python.exe -m harness.specialist_validation --calcular
```

```powershell
.\.venv\Scripts\python.exe -m harness.build_demo_validation
```

El lector rechaza borradores, ejemplos, correos de dominio reservado e
instrumentos sin firma, y avisa si hay menos de 5 válidos.

## Qué exige el protocolo

Entre 5 y 7 especialistas con maestría o doctorado en IA, ciencia de datos, big
data o arquitectura de software; o jefatura del área con 3 años o más. Cada uno
aporta perfil verificable, constancia de aceptación e instrumento firmado.
