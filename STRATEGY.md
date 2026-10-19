\# LOG-8092 — Documentación de la estrategia



\## 1. Objetivo



La estrategia busca despachar los envíos utilizando transportistas compatibles con la zona, las capacidades requeridas y la disponibilidad operativa, respetando las restricciones de agrupamiento y reduciendo los costos y tiempos de entrega.



\## 2. Cambios realizados



\### 2.1 Tratamiento de entregas fallidas



Se modificó `on\_delivery\_failed` para no volver a incorporar a la cola los envíos que ya alcanzaron un estado terminal. Los envíos que todavía pueden reintentarse se vuelven a encolar.



\### 2.2 Selección de transportistas



La selección considera la disponibilidad de unidades, la operación en el momento del despacho, la cobertura de la zona y las capacidades requeridas por los envíos.



\### 2.3 Despacho por lotes



Se incorporó agrupamiento por `delivery\_cluster\_id`, zona e intento. El tamaño del lote está limitado por la capacidad efectiva del transportista. Se lleva un registro local de unidades disponibles para evitar asignar más de una operación por unidad durante el mismo tick.



Los envíos que aún no están listos, cuyo reintento no es elegible o que no encuentran un transportista compatible permanecen pendientes. Si un despacho es rechazado, los envíos del lote se conservan en la cola.



\## 3. Pruebas realizadas



Las siguientes pruebas públicas se ejecutaron localmente:



| Prueba | Resultado observado |

|---|---|

| `python run.py` | COMPLETED; 5.000 envíos; 5.000 entregados; SLA 0,003; RCP 9,947; tiempo medio 231,486 minutos; coste 4.199.237 céntimos |

| `python run\_150k.py` | COMPLETED; 150.000 envíos; 149.970 entregados; SLA 0,004793; RCP 9,908; tiempo medio 220,691 minutos; coste 129.575.174 céntimos |

| `python -m pytest -v tests\\test\_candidate\_strategy\_smoke.py` | 2 pruebas aprobadas |



En el caso público de 150.000 envíos, el informe registró 30 envíos devueltos a bóveda, cero envíos sin resolver, cero rechazos de despacho y cero incumplimientos de retención voluntaria. La tasa global de incumplimiento de SLA fue 0,4793 %.



El coste superó el presupuesto de referencia indicado en el informe. Este resultado se documenta como una limitación y no se presenta como una optimización de coste garantizada.



\## 4. Interpretación y limitaciones



Los resultados corresponden a casos públicos de desarrollo; no permiten afirmar que la estrategia superará los escenarios privados de evaluación. No se han validado localmente los 32 casos de contrato ni los escenarios privados.



El agrupamiento puede mejorar el aprovechamiento de los lotes, pero su eficiencia observada en el caso de 150.000 envíos fue aproximadamente 6,98 % según el informe. Debe tenerse en cuenta que los grupos con requisitos de capacidades diferentes necesitan especial atención para evitar retener envíos que sí podrían despacharse individualmente o en un subgrupo compatible.



No se afirma que la estrategia sea óptima ni que garantice una calificación. Los resultados dependen de las reglas del simulador y de los escenarios evaluados.



\## 5. Uso de herramientas de IA



Se utilizó ChatGPT como apoyo para analizar el código, identificar problemas de lógica, proponer modificaciones y organizar la documentación. Las pruebas descritas son las ejecutadas localmente. Las herramientas adicionales de IA deben declararse únicamente si efectivamente se utilizaron en este trabajo.



\## 6. Verificación de entrega



La estrategia final debe copiarse en `submission/candidate\_strategy.py`. Antes de entregar, se debe comprobar que esa copia coincida con el archivo evaluado, validar `submission\_manifest.json`, revisar los archivos requeridos y confirmar que la rama `main` contenga la versión final.



La documentación describe los resultados observados y las limitaciones conocidas; no sustituye la evaluación oficial.

