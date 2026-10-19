# LOG-8092 — Documentación integral de la estrategia

## 1. Objetivo y enfoque de la solución

La estrategia tiene como objetivo gestionar el despacho de envíos mediante una selección compatible de transportistas y un sistema de agrupamiento por lotes. La solución considera las restricciones operativas del simulador, los requisitos particulares de cada envío, la disponibilidad de unidades, los reintentos y los plazos de entrega.

El problema no consiste únicamente en elegir el transportista más barato. Una decisión basada exclusivamente en el precio puede aumentar los tiempos de entrega, reducir la fiabilidad y provocar incumplimientos del SLA. Por otro lado, priorizar siempre al transportista más fiable puede incrementar el coste operativo. Por ello, se buscó equilibrar tres aspectos: coste, tiempo de entrega y experiencia del cliente, respetando en todo momento las restricciones obligatorias.

La solución se desarrolló de forma iterativa. Primero se corrigieron los problemas de gestión de la cola y compatibilidad operativa; posteriormente se incorporó el despacho por lotes y se mejoró la selección de transportistas; finalmente, se compararon variantes mediante los casos públicos de 5.000 y 150.000 envíos.

## 2. Reglas operativas consideradas

### 2.1 Compatibilidad de los envíos

Antes de despachar un envío, la estrategia debe considerar:

- La zona que cubre el transportista y su cobertura exacta del envío.
- Las capacidades requeridas por el envío.
- La operación del transportista en el instante del despacho.
- La cantidad de unidades disponibles y la capacidad efectiva.
- La disponibilidad temporal del envío.
- La elegibilidad de los reintentos.

El precio no sustituye estas condiciones. Un transportista económico no es una alternativa válida si no puede operar en la zona, carece de una capacidad requerida o no dispone de unidades libres.

### 2.2 Agrupamiento por lotes

Los envíos solo pueden agruparse cuando comparten `delivery_cluster_id`, zona e intento. Además, cada envío debe ser compatible con el transportista que recibe el lote y el tamaño del lote debe respetar su capacidad efectiva.

La capacidad de agrupamiento no debe confundirse con la compatibilidad. Un lote puede tener espacio disponible y, aun así, contener envíos que requieran capacidades diferentes. Por ello, la estrategia debe identificar un subconjunto que el mismo transportista pueda atender, en lugar de asumir que todos los envíos agrupados son compatibles.

### 2.3 Reintentos y estados terminales

Cuando ocurre un fallo, la estrategia distingue entre envíos que todavía pueden reintentarse y aquellos que han alcanzado un estado terminal. Los primeros vuelven a la cola según su elegibilidad temporal; los segundos no deben reingresar a la cola.

La estrategia también considera `retry_eligible_at` cuando está disponible. De esta manera, un envío cuyo reintento todavía no está permitido permanece pendiente y no se despacha antes de tiempo.

### 2.4 Retención de envíos

La espera no puede utilizarse para aplazar indefinidamente un envío compatible. Las reglas públicas establecen un máximo de 45 minutos naturales para la retención; con ticks de 15 minutos, es necesario actuar antes de cruzar el límite. La estrategia no debe mantener voluntariamente pendiente un envío si existe un transportista compatible, operativo y con una unidad libre que pueda aceptarlo bajo las reglas aplicables.

## 3. Evolución de la estrategia

### 3.1 Versión inicial: asignación simple

La versión inicial utilizaba una asignación sencilla de envíos a transportistas y generaba lotes de tamaño muy reducido. Era una base útil para comenzar, pero no aprovechaba suficientemente las oportunidades de agrupamiento ni incorporaba de forma completa las restricciones de compatibilidad.

En el caso público de 5.000 envíos, esta versión registró 5.000 entregas, una tasa de incumplimiento del SLA de 0,30 %, un RCP de 9,947, un tiempo medio de entrega de 231,486 minutos y un coste de 4.199.237 céntimos.

En el caso de 150.000 envíos, registró 149.970 entregas, un incumplimiento del SLA de 0,4793 %, un RCP de 9,908, un tiempo medio de 220,691 minutos y un coste de 129.575.514 céntimos.

Estos valores constituyen la referencia inicial de desarrollo, no una garantía sobre el resultado de la evaluación oficial.

### 3.2 Primera corrección: gestión de entregas fallidas

Se modificó `on_delivery_failed` para que los envíos con estado terminal no volvieran a incorporarse a la cola. Los envíos que todavía pueden reintentarse se reencolan para que la lógica de despacho pueda volver a evaluarlos.

Esta modificación busca evitar dos problemas: reintentar envíos que ya finalizaron y perder la oportunidad de reintentar aquellos que todavía pueden entregarse. La elegibilidad temporal sigue siendo necesaria; reencolar no significa despachar inmediatamente.

### 3.3 Segunda corrección: selección de transportistas compatibles

La lógica de selección pasó a considerar la cobertura de zona, las capacidades requeridas, el estado operativo del transportista y sus unidades disponibles.

También se mantiene un registro local de unidades disponibles durante el tick, de manera que una unidad utilizada en una operación no vuelva a considerarse libre para otra operación del mismo periodo.

Esta corrección separa las condiciones obligatorias de compatibilidad de los criterios económicos y de fiabilidad empleados para ordenar las alternativas válidas.

### 3.4 Tercera corrección: despacho por lotes

Se incorporó el agrupamiento por `delivery_cluster_id`, zona e intento, respetando la capacidad efectiva del transportista.

Durante el desarrollo se identificó una limitación importante: considerar conjuntamente los requisitos de capacidades de todos los envíos de un grupo podía impedir despachar un subconjunto que sí resultaba compatible. Por ejemplo, si varios envíos de un mismo grupo necesitan una capacidad especial y otros no, el transportista puede atender algunos envíos aunque no pueda atenderlos todos.

La lógica se corrigió para que la selección pueda identificar subconjuntos compatibles por transportista. Los envíos despachados se retiran de la cola y los que no se despacharon permanecen pendientes para una evaluación posterior.

También se contempla el rechazo de un despacho: si el servicio devuelve una operación como no aceptada, los envíos del lote deben conservarse en la cola en lugar de perderse.

### 3.5 Cuarta fase: comparación de criterios de selección

Se evaluaron alternativas para equilibrar el coste, el tiempo y la fiabilidad.

**Variante orientada al menor coste.** La selección priorizaba transportistas económicos. En la prueba de 150.000 envíos, el coste bajó a 85.353.053 céntimos, pero el tiempo medio aumentó a 265,244 minutos, el RCP disminuyó a 9,887 y el incumplimiento del SLA subió a 0,5413 %. Aunque fue la alternativa más económica de las comparadas, el resultado mostró que reducir el coste no era suficiente para mantener el equilibrio general.

**Variante equilibrada.** Se adoptó un criterio que considera la fiabilidad, el tiempo y el coste para los envíos `VIP_BLACK`, mientras que para otras selecciones se mantiene un enfoque más orientado a la economía operativa. El objetivo es no sacrificar de forma desproporcionada la experiencia de los envíos más sensibles al servicio, sin encarecer indiscriminadamente todas las operaciones.

**Experimento con prioridad de fiabilidad limitada.** Se probó aplicar la prioridad de fiabilidad de los envíos `VIP_BLACK` únicamente en el primer intento. En el caso de 150.000 envíos, el coste fue de 90.667.954 céntimos, pero el RCP bajó a 9,911 y el tiempo medio aumentó a 261,709 minutos. La reducción de coste fue pequeña respecto a la variante equilibrada y algunos indicadores empeoraron. Por ello, este experimento se descartó y se restauró la variante equilibrada.

Esta evolución refleja que no se eligió la alternativa con el menor coste de manera aislada, sino una combinación con mejores resultados globales en los indicadores comparados.

## 4. Resultados de la versión final seleccionada

| Indicador | Caso de 5.000 envíos | Caso de 150.000 envíos |
|---|---:|---:|
| Estado | COMPLETED | COMPLETED |
| Envíos admitidos | 5.000 | 150.000 |
| Envíos entregados | 4.999 | 149.957 |
| Devueltos a bóveda | 1 | 43 |
| Sin resolver | 0 | 0 |
| Incumplimiento del SLA | 0,26 % | 0,4407 % |
| RCP | 9,960 | 9,923 |
| Tiempo medio de entrega | 260,241 min | 261,526 min |
| P95 del tiempo de entrega | 1.632 min | 1.633 min |
| Coste total | 3.180.092 céntimos | 90.842.180 céntimos |

En ambas ejecuciones se registraron cero incumplimientos de retención voluntaria y cero despachos rechazados. El caso de 150.000 envíos registró 165.889 intentos aceptados, 154.405 lotes aceptados y 15.932 intentos fallidos antes de los resultados finales. Los fallos de intento no equivalen necesariamente a envíos no entregados, ya que un envío puede tener reintentos elegibles.

En el caso de 150.000 envíos, los incumplimientos del SLA se concentraron principalmente en `VIP_BLACK`: 620 de los 7.572 envíos de esta categoría incumplieron el SLA (8,19 %). En comparación, las cifras fueron 7 incumplimientos en `BUSINESS`, 14 en `SME` y 20 en `STANDARD`. Este resultado es una limitación importante: la atención prioritaria a una categoría no eliminó el incumplimiento de su SLA.

## 5. Análisis de coste y compromisos

El coste de la ejecución final de 5.000 envíos fue 3.180.092 céntimos, frente a un presupuesto de referencia de 3.000.000 céntimos. La diferencia fue de 180.092 céntimos. El caso de 150.000 envíos costó 90.842.180 céntimos, es decir, 842.180 céntimos por encima del presupuesto de referencia de 90.000.000 céntimos.

En ambos casos, los informes consultados indicaron que no se superó el umbral de contingencia correspondiente. Por ello, la estrategia no puede describirse como la de menor coste ni como una solución que siempre respeta el presupuesto de referencia.

La comparación con la variante económica muestra el compromiso principal: una reducción considerable del coste puede acompañarse de una caída en el RCP, mayores tiempos medios de entrega y una tasa superior de incumplimiento del SLA. La variante equilibrada conserva un coste mayor que la alternativa económica, pero presenta mejores valores en los indicadores de servicio comparados.

## 6. Pruebas de regresión locales

Además de los casos públicos, se ejecutaron siete pruebas locales: dos pruebas de humo y cinco pruebas de regresión.

Las pruebas de regresión comprueban que los envíos incompatibles permanezcan pendientes; que grupos con requisitos de capacidades diferentes puedan generar subconjuntos compatibles; que no se despache un reintento antes de su elegibilidad; que un despacho rechazado no provoque la pérdida de envíos; y que los fallos terminales no vuelvan a encolarse.

El resultado observado fue de siete pruebas aprobadas. Estas pruebas detectan errores concretos de lógica, pero no equivalen a los 32 casos oficiales de contrato.

## 7. Limitaciones y riesgos pendientes

Los casos públicos confirmaron la ejecución de la estrategia en dos escalas, sin envíos sin resolver ni incumplimientos de retención voluntaria. No obstante, persisten varios riesgos: incumplimientos del SLA, devoluciones a bóveda, un coste por encima del presupuesto de referencia y tiempos de cola elevados para algunos envíos.

No se dispone de una ejecución local de los 32 casos oficiales de contrato ni de los escenarios privados de evaluación. Por tanto, no se afirma que la solución esté libre de errores en todos los escenarios ni que vaya a superar la calificación oficial.

La optimización futura debería revisar especialmente los incumplimientos de `VIP_BLACK`, el percentil 95 de entrega, la utilización real de los lotes y el coste por categoría, manteniendo las restricciones de compatibilidad, reintento y retención. Cualquier cambio adicional debe compararse con la versión final seleccionada mediante las mismas pruebas para evitar optimizar un indicador a costa de otros.

## 8. Uso de herramientas de IA y responsabilidad

Se utilizaron ChatGPT, Claude y Gemini como herramientas de apoyo para analizar el código, estudiar alternativas, revisar la lógica, proponer modificaciones y organizar la documentación. La selección de la versión final se basó en los resultados observados de las pruebas públicas y los experimentos locales descritos en este documento.

Admito, como candidata la responsabilidad de haber revisado y comprendido el código entregado. Los resultados documentados corresponden a ejecuciones reales conocidas; no se presentan como resultados de evaluación oficial aquellos que no se han ejecutado.

## 9. Verificación final de entrega

Antes de la entrega se debe verificar que `submission/candidate_strategy.py` coincida con el `candidate_strategy.py` evaluado, que `submission_manifest.json` sea válido y refleje las herramientas utilizadas, y que todos los archivos requeridos estén incluidos.

Las pruebas locales se ejecuten correctamente y que la rama `main` contenga y tenga publicada la versión final. La entrega debe incluir el código, la documentación y el registro técnico de las pruebas y decisiones tomadas.

La estrategia documentada representa la mejor variante seleccionada entre las alternativas probadas localmente; no constituye una garantía de resultado en los escenarios privados ni sustituye la evaluación oficial.
