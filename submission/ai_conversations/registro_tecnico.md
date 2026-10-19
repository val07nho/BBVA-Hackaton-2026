# LOG-8092 — Registro técnico de asistencia con IA

## 1. Objetivo

Registrar las decisiones técnicas, las iteraciones de mejora, las pruebas ejecutadas y los criterios utilizados para seleccionar la versión final de la estrategia de despacho. El desarrollo se orientó a mejorar la compatibilidad operativa, la gestión de reintentos y el aprovechamiento de lotes, manteniendo un equilibrio entre coste, tiempo de entrega y calidad del servicio.

## 2. Análisis inicial

La primera versión sirvió como referencia para evaluar el comportamiento de la estrategia frente a los casos públicos del simulador. A partir de sus resultados, se identificaron oportunidades de mejora en el aprovechamiento de los lotes, la selección de transportistas compatibles y el tratamiento de las entregas fallidas.

La optimización se planteó como un problema de decisión con varios objetivos. Seleccionar únicamente al transportista más económico podía reducir el coste, pero no necesariamente ofrecer el mejor resultado en RCP, tiempo medio de entrega o cumplimiento del SLA. Por ello, las modificaciones se evaluaron considerando los resultados del simulador y el cumplimiento de las restricciones operativas.

## 3. Cambios técnicos y decisiones tomadas

### 3.1 Gestión de entregas fallidas y reintentos

Se modificó `on_delivery_failed` para distinguir entre envíos terminales y envíos que todavía pueden reintentarse.

Los envíos terminales dejan de incorporarse a la cola, evitando intentos innecesarios. Los envíos que todavía pueden reintentarse se vuelven a encolar para su evaluación posterior, respetando la elegibilidad temporal correspondiente.

Esta modificación busca mantener la coherencia del ciclo de vida de cada envío y evitar tanto los reintentos improcedentes como la pérdida de envíos que todavía pueden entregarse.

### 3.2 Selección de transportistas

La selección se amplió para considerar las condiciones que determinan si un transportista puede atender un envío:

- Cobertura de la zona correspondiente.
- Capacidades requeridas por el envío.
- Disponibilidad operativa en el instante del despacho.
- Unidades disponibles y capacidad efectiva.
- Elegibilidad temporal del envío o de su reintento.

Las restricciones anteriores se consideran condiciones de compatibilidad, no simples preferencias. El precio se utiliza para comparar alternativas válidas, pero no para justificar una asignación incompatible.

También se mantiene un registro local de unidades disponibles durante el tick para evitar que una misma unidad se asigne a más de una operación dentro del mismo periodo.

### 3.3 Agrupamiento y despacho por lotes

Se incorporó el agrupamiento por `delivery_cluster_id`, zona e intento, respetando la capacidad efectiva del transportista.

Durante el desarrollo se identificó una limitación en el tratamiento de grupos que contienen envíos con requisitos de capacidades diferentes. Evaluar todos los envíos como un único conjunto podía impedir el despacho de un subconjunto que sí era compatible con un transportista.

La selección se ajustó para identificar subconjuntos compatibles según las capacidades del transportista. Los envíos despachados se retiran de la cola y los restantes continúan pendientes para ser evaluados posteriormente. Asimismo, si un despacho es rechazado, los envíos correspondientes se conservan en la cola.

Estas modificaciones buscan aprovechar las oportunidades de agrupamiento sin sacrificar las condiciones obligatorias de compatibilidad.

### 3.4 Comparación de criterios de selección

Se compararon variantes con diferente énfasis en coste y calidad del servicio.

**Variante orientada al coste.** En el caso público de 150.000 envíos, esta alternativa obtuvo un coste de 85.353.053 céntimos, un RCP de 9,887, un tiempo medio de entrega de 265,244 minutos y un incumplimiento del SLA de 0,5413 %. Los resultados mostraron una reducción considerable del coste respecto de otras variantes, aunque acompañada de un RCP inferior y mayores tiempos de entrega.

**Variante equilibrada.** Se seleccionó una política que considera fiabilidad, tiempo y coste para la categoría `VIP_BLACK`, manteniendo un enfoque más orientado al coste para otras selecciones. Esta decisión buscó equilibrar la calidad del servicio con el gasto operativo, evitando aplicar una política costosa de forma indiscriminada a todos los envíos.

**Experimento de prioridad limitada al primer intento.** Se probó restringir la prioridad de fiabilidad de `VIP_BLACK` únicamente al primer intento. En el caso de 150.000 envíos, el coste fue de 90.667.954 céntimos, el RCP fue de 9,911 y el tiempo medio de entrega fue de 261,709 minutos. Aunque el coste disminuyó frente a la variante equilibrada, los indicadores de RCP y tiempo medio empeoraron. Por ello, el cambio no se conservó y se restauró la variante equilibrada.

La elección final se basó en la comparación de resultados, no únicamente en el menor coste. La variante equilibrada fue la seleccionada entre las alternativas locales probadas.

## 4. Pruebas ejecutadas y resultados observados

### 4.1 Caso público de 5.000 envíos

**Comando ejecutado:** `python run.py`

| Indicador | Resultado |
|---|---:|
| Estado de ejecución | COMPLETED |
| Envíos admitidos | 5.000 |
| Envíos entregados | 4.999 |
| Devueltos a bóveda | 1 |
| Sin resolver | 0 |
| Incumplimiento del SLA | 0,26 % |
| RCP | 9,960 |
| Tiempo medio de entrega | 260,241 minutos |
| P95 del tiempo de entrega | 1.632 minutos |
| Coste total | 3.180.092 céntimos |
| Incumplimientos de retención voluntaria | 0 |

### 4.2 Caso público de 150.000 envíos

**Comando ejecutado:** `python run_150k.py`

| Indicador | Resultado |
|---|---:|
| Estado de ejecución | COMPLETED |
| Envíos admitidos | 150.000 |
| Envíos entregados | 149.957 |
| Devueltos a bóveda | 43 |
| Sin resolver | 0 |
| Incumplimiento del SLA | 0,4407 % |
| RCP | 9,923 |
| Tiempo medio de entrega | 261,526 minutos |
| P95 del tiempo de entrega | 1.633 minutos |
| Coste total | 90.842.180 céntimos |
| Incumplimientos de retención voluntaria | 0 |

El informe de 150.000 envíos registró 165.889 intentos aceptados, 154.405 lotes aceptados y 15.932 intentos fallidos. Estos últimos corresponden a intentos que fallaron durante la operación, no necesariamente a envíos que terminaron sin entregarse, puesto que algunos podían volver a intentarse.

### 4.3 Interpretación de los resultados

Ambos casos públicos finalizaron correctamente, sin envíos sin resolver ni incumplimientos de retención voluntaria. Sin embargo, se registraron devoluciones a bóveda e incumplimientos del SLA.

En el caso de 150.000 envíos, el incumplimiento del SLA se concentró principalmente en `VIP_BLACK`: 620 de sus 7.572 envíos incumplieron el SLA. Esta información permite identificar una línea de mejora específica para futuras iteraciones.

El coste final de 3.180.092 céntimos en el caso de 5.000 envíos superó el presupuesto de referencia de 3.000.000 céntimos en 180.092 céntimos. Para 150.000 envíos, el coste fue de 90.842.180 céntimos, es decir, 842.180 céntimos por encima de la referencia de 90.000.000 céntimos. Los informes indicaron que no se superaron los umbrales de contingencia correspondientes.

Por consiguiente, los resultados evidencian una ejecución satisfactoria en términos de finalización y gestión de la cola, pero también señalan oportunidades de mejora en el cumplimiento del SLA, especialmente para `VIP_BLACK`, el tiempo de entrega y el coste total.

## 5. Pruebas de regresión locales

**Comando ejecutado:** `python -m pytest -v tests`

**Resultado observado:** siete pruebas aprobadas.

La suite incluye dos pruebas de humo y cinco pruebas locales de regresión:

1. Verificación de que un envío incompatible permanezca pendiente.
2. Verificación del despacho de subconjuntos con capacidades compatibles.
3. Verificación de que un reintento no se despache antes de su elegibilidad temporal.
4. Verificación de que un despacho rechazado no provoque la pérdida del envío.
5. Verificación de que un fallo terminal no vuelva a encolar el envío.

Estas pruebas complementan los casos públicos y ayudan a detectar regresiones en la lógica modificada. Constituyen pruebas locales específicas; no deben interpretarse como una ejecución de los 32 casos oficiales de contrato.

## 6. Herramientas de IA y responsabilidad

Se utilizaron ChatGPT, Claude y Gemini como herramientas de apoyo durante el análisis de la estrategia, la exploración de alternativas, la revisión de la lógica y la preparación de la documentación.

Las propuestas se contrastaron con el código, las reglas disponibles y los resultados obtenidos localmente. Se compararon alternativas y se descartó una modificación cuando sus resultados no justificaron conservarla.

La candidata asume la responsabilidad de revisar y comprender el código presentado. Los resultados registrados corresponden a las ejecuciones conocidas del entorno de desarrollo, sin atribuir a las pruebas locales un alcance superior al realmente verificado.

## 7. Alcance de la validación y seguimiento

La validación documentada comprende dos casos públicos de ejecución y siete pruebas locales. No se dispone de resultados locales de los escenarios privados ni de una ejecución completa de los 32 casos oficiales de contrato.

Como próximos focos técnicos se identifican la reducción de incumplimientos del SLA en `VIP_BLACK`, la mejora del P95 de entrega y el aprovechamiento de los lotes sin vulnerar las restricciones operativas ni incrementar desproporcionadamente el coste.

La versión equilibrada se conserva como la variante seleccionada entre las alternativas probadas. Cualquier modificación posterior debe compararse con ella usando las mismas ejecuciones y pruebas, documentando los resultados observados antes de reemplazarla.

## 8. Verificación de los archivos de entrega

Antes de la entrega final, se debe comprobar que `submission/candidate_strategy.py` coincida con `candidate_strategy.py`, validar `submission_manifest.json`, revisar los archivos requeridos y ejecutar las pruebas locales.

Finalmente, debe confirmarse que la rama `main` contenga y tenga publicada la versión definitiva del código y la documentación.

Este registro distingue las decisiones de desarrollo, las pruebas realmente ejecutadas y las limitaciones de la validación local para facilitar la revisión técnica de la solución.