```mermaid
---
config:
  flowchart:
    curve: linear
---
graph TD;
	__start__([<p>__start__</p>]):::first
	guardrail_entrada(guardrail_entrada)
	agente(agente)
	herramientas_protegidas(herramientas_protegidas)
	evaluador_riesgo_clinico(evaluador_riesgo_clinico)
	aprobacion_humana(aprobacion_humana)
	memoria_largo_plazo(memoria_largo_plazo)
	__end__([<p>__end__</p>]):::last
	__start__ --> guardrail_entrada;
	agente -.-> evaluador_riesgo_clinico;
	agente -.-> herramientas_protegidas;
	aprobacion_humana --> agente;
	evaluador_riesgo_clinico -.-> aprobacion_humana;
	evaluador_riesgo_clinico -.-> memoria_largo_plazo;
	guardrail_entrada -.-> __end__;
	guardrail_entrada -.-> agente;
	herramientas_protegidas --> agente;
	memoria_largo_plazo --> __end__;
	classDef default fill:#f2f0ff,line-height:1.2
	classDef first fill-opacity:0
	classDef last fill:#bfb6fc

```
