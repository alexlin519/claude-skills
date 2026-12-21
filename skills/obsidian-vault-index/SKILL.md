---
name: obsidian-vault-index
description: Local semantic search over an Obsidian vault - find related notes, suggest where a new note belongs, and check that quoted sentences really exist. 给 Obsidian 库建本地语义索引：找相关笔记、建议归档位置、核验引文不是编的。触发 / triggers："这篇跟哪些笔记有关" "该归到哪" "find related notes" "where should this note go"。
---

# obsidian-vault-index ｜ Obsidian 语义检索

中英文都能用，全程本机。没装句向量就自动退回关键词匹配。

```bash
pip3 install sentence-transformers numpy     # 可选，第一次会下载模型
I=~/.claude/skills/obsidian-vault-index/vault_index.py
python3 $I build    --vault V                       # 建索引；之后只更新改过的笔记
python3 $I search   --vault V --file F --top 10     # 相关笔记 + 文件夹投票
python3 $I concepts --vault V --queries "a|b|c"     # 一次查多个概念
python3 $I slots    --vault V --query "道歉"         # 只有标题、没正文的空壳笔记
python3 $I verify   --vault V --file F              # 核验引文
python3 $I tree     --vault V                       # 文件夹结构
```

索引在 `<vault>/.vault_index/`，不改任何笔记。可选配置 `.vault_index/config.json`，写法见 `vault_index.py` 文件头。

## 找相关笔记

1. `search` 拿候选，再**打开原文读**。分数高不等于真有关系。
2. 每条关系都给一句原文作证，写成 `[[^^原句]]`，单行、逐字照抄。找不到能引的句子就不说有关系。
3. 写完跑 `verify`。报缺失的引文必须改掉或删掉，不能留着。

## 建议归档位置

1. 看 `search` 的 `folder_votes`。
2. 再跑 `slots`：已经建好标题但没写正文的笔记不在主索引里，漏看就会误报「没有这个分类」。
3. 给一个首选、一个备选，带理由。移动文件之前先问用户。
