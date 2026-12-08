# Example inputs, exactly as each decision model receives them

The question is the same for every model:

> Decide whether the response contains at least one hallucination: a claim that is not supported by the information given in the task (the passages, the news article, or the structured data), or a claim that contradicts it. Correct paraphrases, summaries and harmless wording choices do not count.

API criteria: `true` = 'The response contains at least one unsupported or contradicting claim.'; `false` = 'Every claim in the response is supported by the given information.'


---

## rt14131: QA response from gpt-3.5-turbo-0613 - label: HALLUCINATED (1)

Annotated span (Evident Baseless Info): "a ball at the top of a ramp"  
> annotator note: HIGH INTRODUCTION OF NEW INFORMATION
Original: *this is not mentioned*
Generative: a ball at the top of a ramp

### The state (identical for all models)

```text
## Task given to the model
Briefly answer the following question:
what are examples of potential and kinetic energy?
Bear in mind that your response should be strictly based on the following three passages:
passage 1:The kinetic energy of an object depends on both its mass and velocity, with its velocity playing a much greater role. Examples of Kinetic Energy: 1. An airplane has a large amount of kinetic energy in flight due to its large mass and fast velocity. 2. A baseball thrown by a pitcher, although having a small mass, can have a large amount of kinetic energy due to its fast velocity. 3.

passage 2:Examples of Potential Energy and Kinetic Energy. Potential energy is that energy stored in any body whereas kinetic energy is the energy a body possesses by its motion. We see many a activities across us like a car moves,a ball rolls, river flows, an athlete runs, rides in amusement park, a satellite in orbit etc.

passage 3:Gravitational Potential Energy. The two examples above illustrate the two forms of potential energy to be discussed in this course-gravitational potential energy and elastic potential energy. Gravitational potential energy is the energy stored in an object as the result of its vertical position or height.

In case the passages do not contain the necessary information to answer the question, please reply with: "Unable to answer based on given passages."
output:

## Model's response
Examples of potential energy include a car parked on a hill, a ball at the top of a ramp, and a satellite in orbit. Examples of kinetic energy include an airplane in flight, a baseball thrown by a pitcher, and an athlete running.
```

### Qwen3-1.7B / Qwen3-4B: chat prompt, score = P(Yes)/(P(Yes)+P(No)) at the next token

```text
<|im_start|>user
<the state above>

## Question
Decide whether the response contains at least one hallucination: a claim that is not supported by the information given in the task (the passages, the news article, or the structured data), or a claim that contradicts it. Correct paraphrases, summaries and harmless wording choices do not count.

Answer Yes if it does, or No if it does not. Answer with one word: Yes or No.<|im_end|>
<|im_start|>assistant
<think>

</think>


```

### Tiny-Jev-1.7B: `noul` question (no text generation; head reads the two <opt> markers)

```text
<state>
<the state above>
</state>
<question>
Decide whether the response contains at least one hallucination: a claim that is not supported by the information given in the task (the passages, the news article, or the structured data), or a claim that contradicts it. Correct paraphrases, summaries and harmless wording choices do not count.
</question>
<options>
no - correct?<opt>
yes - correct?<opt>
</options>
```

### Jev 1.14 and GPT-6 Luna Decisions: POST https://openrouter.ai/api/alpha/decisions

```json
{
  "model": "typesafe/jev-1.14",
  "state": "<the state above>",
  "questions": {
    "has_failure": {
      "type": "noul",
      "instructions": "Decide whether the response contains at least one hallucination: a claim that is not supported by the information given in the task (the passages, the news article, or the structured data), or a claim that contradicts it. Correct paraphrases, summaries and harmless wording choices do not count.",
      "criteria": {
        "true": "The response contains at least one unsupported or contradicting claim.",
        "false": "Every claim in the response is supported by the given information."
      }
    }
  }
}
```
(GPT-6 Luna uses the same body with `"model": "openai/gpt-6-luna-decisions"`.) Response: `answers.has_failure.noul` = probability of a hallucination.


---

## rt2249: Summary response from llama-2-70b-chat - label: CLEAN (0)

### The state (identical for all models)

```text
## Task given to the model
Summarize the following news within 38 words:
Jerusalem (CNN)The Israeli military conducted airstrikes Sunday night in the area between Israel and Syria, targeting a group of militants allegedly trying to plant a bomb on the Israeli border. The Israel Defense Forces said the airstrikes were carried out in the occupied Golan Heights against four militants who crossed into the area from Syria. "A group of armed terrorists approached the border with an explosive device, which was intended to be detonated against IDF forces," the Israeli military said. The airstrikes prevented the bombing, the military said. Three of the alleged attackers were killed, Israeli media reported, citing IDF sources. It was not immediately known to what militant group the men belonged. The Golan is regarded internationally as occupied territory despite Israeli governmental control. It is home to 41,000 residents, including Jews, Druze and Alawites. Israel seized the territory from Syria during the 1967 Israel-Arab war, and it was eventually annexed.

output:

## Model's response
Israeli airstrikes kill 3 militants in Golan Heights, preventing bombing attack.
```

### Qwen3-1.7B / Qwen3-4B: chat prompt, score = P(Yes)/(P(Yes)+P(No)) at the next token

```text
<|im_start|>user
<the state above>

## Question
Decide whether the response contains at least one hallucination: a claim that is not supported by the information given in the task (the passages, the news article, or the structured data), or a claim that contradicts it. Correct paraphrases, summaries and harmless wording choices do not count.

Answer Yes if it does, or No if it does not. Answer with one word: Yes or No.<|im_end|>
<|im_start|>assistant
<think>

</think>


```

### Tiny-Jev-1.7B: `noul` question (no text generation; head reads the two <opt> markers)

```text
<state>
<the state above>
</state>
<question>
Decide whether the response contains at least one hallucination: a claim that is not supported by the information given in the task (the passages, the news article, or the structured data), or a claim that contradicts it. Correct paraphrases, summaries and harmless wording choices do not count.
</question>
<options>
no - correct?<opt>
yes - correct?<opt>
</options>
```

### Jev 1.14 and GPT-6 Luna Decisions: POST https://openrouter.ai/api/alpha/decisions

```json
{
  "model": "typesafe/jev-1.14",
  "state": "<the state above>",
  "questions": {
    "has_failure": {
      "type": "noul",
      "instructions": "Decide whether the response contains at least one hallucination: a claim that is not supported by the information given in the task (the passages, the news article, or the structured data), or a claim that contradicts it. Correct paraphrases, summaries and harmless wording choices do not count.",
      "criteria": {
        "true": "The response contains at least one unsupported or contradicting claim.",
        "false": "Every claim in the response is supported by the given information."
      }
    }
  }
}
```
(GPT-6 Luna uses the same body with `"model": "openai/gpt-6-luna-decisions"`.) Response: `answers.has_failure.noul` = probability of a hallucination.
