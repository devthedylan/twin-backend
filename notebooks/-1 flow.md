How the flow is in general


Raw Data for RAG is either
pdf files or mdx directlly from blog



-> chunked -> vectorized -> placed inside .db -> queried -> reranked + filter with JEV -> add surrouding info -> reranked + filter with JEV --> augment -> generate

0 so data pdf to markdown
1 chunking
2 embedding / vectorization + place .db, use perplexity V1 0.06 [cheap] + reranking using jev
3 adding surrounding info + reranking with jev
4 Augment + generate

.db design

raw_file
id, raw_file_name, raw_file_format, file_path

processed_file
id, raw_file_id, file_path, file_format

chunks
id, processed_file_id, index_within_file, text_chunk

vector,
vector, chunk_id, processed_file_id, index_within_file

since data is not alot im thinking manual process is easier so no transform needed