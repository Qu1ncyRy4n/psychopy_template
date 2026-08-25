This repo is an attempt to use code from my previous

What will have to be added, agumented, removed, revised
- General rehash on design overall: could files be organized better? Should data be stored elsewhere?
- Labwise standardization of variable names
- integration of cclab matlab tools and
- atomic validation / dep injection: Able to internally debug / simulate plugin, then a i/o test suite to validate working inputs: ie: isolateable test away from rig, and at rig: debugging is never 'full stack' or requires global changes.
- compatible with multiple input frameworks: works with eyna (can be fragile, not used at the moment) and eyelink.
- synchronization with neural data
- well structured data in open formats like csv or well known binary formats: propriotary / matlab avoidant
- Must eval against existing tools: Must be as fast as matlab alternative, must be runnable on windows machine, must work with same exisitng hardware and frameworks.
- Ideally as simple to extend or build experiements as easily as possible: 
- good debugging tools / possibly an efficient and well design api -> cli for agent debugging. 
- written on strict / opinionated python: ideally using strict linters, compilers, or other similar tools.
- incoperates a wider genearlized toolset, possibly as a sort of front interface of tools to be callable as a library. Ideally experiments designed in ~300 lines or less.
- good logging, possible optional state saving. Must be change resilient. 0

This will also be paired with a proposal to
1. Start a labwide gh org
2. Encouraged move to FOSS tooling
3. Lab agreed standard for var names and data organization throughout the whole lab. 
4. Must be shown in a way that is generative, well scoped, and viable in a realtively short amount of time. 

Again, this will not fly without timing validation. Xiaomo said viable wiggle room is about 5ms. I believe psychopy now runs on the same underlying engine as psychotoolbox.
We have some double edged swords here: We have more freedom to make choices outside of prev paradigms, but also more ambiguity.

Code principles:
- modular, extensible, simple interface: tough inheritable / updateable framework with simple surface
- hard now (dev) easy later (exp running): use ridged deterministic tools like uv.lock or flake.lock, strict compilers (closer to rust the better), and good coding practices at the front: Hard, at home development in exchange for replicable and smooth experiment running. Also includes dep injection: a lot more code arch now, but creates a seperatation layer between home and in lab: I.e: one var name change in the hardware interface layer vs 14 fn profile changes across all files. Also: For agentic coding, go with the 'over design now' phi, cdint style.
- FOSS: self explaintory
- Literate: has onboarding, data analysis, replicability,
- performant: justifiable or an improvement against exisiting code.

Possible ventures:
- If we do some sort of infra work in GO, I can justify working on it through my job possibly.
- rust: Move preferred 'hard now easy later' choice.
but diff langs only really neccesary if doing deeper engine work, which I'd like to stay away from.

inside:
`cclab_movie_project`: Something that we'll have to loosely replicate behavior/performance of, so good place to draw var names, see how and what the code interacts with hardward (see within, submod `Code/ccllab-matlab-tools`). This task will no longer be used.
and submodule 'RoSE_Task_Code'
also not using any of these paradigms, but the primary body of useful code is in `session_1_task_code/2_dst_er_EYNA/`, This is the model for the code, but it is worth revising and reconsidering the interface, etc. We might find some use in the 'mystery code section.'
Ideally, these repose will be replace as soon as possible. They are for now read only, and inited as git submods. 

I think a body of 1-3 simple example paradigms like a stroop task would be useful.as a template.
Also need dummy mode for both eyelink and eyna.
I'll run flakes on my computer for convenience but will assume the default is uv, and create an equiv window running script instead of just the bash script.

I will need to set up a mogent agents.yaml enforcing some of these principles and agentic workflow.

This project is eventually meant as a front facing resume piece pushing a sort of psych / neuro devops capability, so we'll either make dev rocky and emotional then clean git history, or be clean from the start. 
