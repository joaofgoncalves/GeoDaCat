# 18. Themes come from evidence, and say so

**Status:** accepted, 2026-12-21

A theme was given by the first word that matched. "Rede" (network) stood for transport, so that every network was a road network, also one of weather stations. And nobody could see that it was a guess.

**Now**

- Words in the name, the metadata, the attributes and the folders give points, in this order of weight. The longest phrase wins: a "sea surface temperature" is about the sea.
- Words with several meanings (`weak`) never decide alone. No theme is better than a wrong one.
- An official list that the metadata name (ISO 19115, INSPIRE) counts more than any guess.
- Each theme keeps its certainty and its reasons (`dataset.theme_why`): `taught`, `stated`, `likely`, `unsure`. The interface shows them beside the theme and marks doubtful ones in lists.
- The vocabulary is a text file (`catalog/themes.toml`) with stems, so that one entry covers many forms and languages.
- Users add words that hold for them, or take the meaning from a word. These come before ours. A theme chosen for one dataset comes before everything.

**Not chosen:** a language model or trained classifier. It would need a download of hundreds of megabytes or the internet, could not say why, and could not be corrected with one word.

**Consequences:** some datasets that had a theme by luck have none now. The filter "No theme" finds them, and one word can settle many.
