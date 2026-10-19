\# Registro técnico de asistencia con IA — LOG-8092



\## 1. Objetivo



Documentar el apoyo de herramientas de IA durante el análisis, la modificación, las pruebas y la preparación de la entrega de la estrategia.



\## 2. Problemas analizados y decisiones



\### 2.1 Envíos en estado terminal



Se detectó que volver a encolar un envío después de un fallo terminal podía generar intentos de despacho innecesarios. Se modificó `on\_delivery\_failed` para no reencolar los envíos terminales y para conservar los reintentos de aquellos que todavía no habían finalizado.



\### 2.2 Selección de transportistas



Se revisó la selección para considerar la cobertura exacta de la zona, la disponibilidad operativa, las unidades disponibles y las capacidades requeridas.



Durante una modificación anterior se produjo un error de indentación que ocasionó que faltara el método `\_select\_carrier`. Se corrigió la indentación y las pruebas de humo volvieron a pasar.



\### 2.3 Agrupamiento de envíos



Se incorporó el despacho por lotes agrupando envíos con el mismo `delivery\_cluster\_id`, zona e intento. El tamaño del lote respeta la capacidad del transportista y se actualiza el registro local de unidades utilizadas durante el tick.



\## 3. Pruebas ejecutadas



\### Caso público de 5.000 envíos



Comando: `python run.py`



Resultado observado: `COMPLETED`; 5.000 envíos admitidos y entregados; SLA 0,003; RCP 9,947; tiempo medio 231,486 minutos; coste 4.199.237 céntimos.



\### Caso público de 150.000 envíos



Comando: `python run\_150k.py`



Resultado observado: `COMPLETED`; 150.000 envíos admitidos, 149.970 entregados, 30 devueltos a bóveda y cero sin resolver; SLA 0,004793; RCP 9,908; tiempo medio 220,691 minutos; coste 129.575.174 céntimos.



El informe registró cero rechazos de despacho y cero incumplimientos de retención voluntaria. El coste superó el presupuesto de referencia, por lo que no se considera que el coste esté optimizado en términos absolutos.



\### Pruebas de humo



Comando: `python -m pytest -v tests\\test\_candidate\_strategy\_smoke.py`



Resultado observado: dos pruebas aprobadas.



\## 4. Alcance y limitaciones



Las pruebas anteriores corresponden a casos públicos y pruebas de humo disponibles en el repositorio. No se han ejecutado localmente los escenarios privados ni se afirma haber aprobado los 32 casos de contrato.



La asistencia de IA se utilizó para analizar posibles errores, proponer cambios y organizar la documentación. El código y los resultados deben revisarse contra las reglas oficiales antes de la entrega.



\## 5. Herramientas



ChatGPT se utilizó como apoyo durante este proceso. Las demás herramientas de IA deben incluirse en el manifiesto solo si se utilizaron efectivamente en el desarrollo de esta estrategia.

