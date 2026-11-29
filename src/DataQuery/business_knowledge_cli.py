"""Chunk, index and inspect business knowledge without invoking a chat LLM."""
import argparse
import asyncio
import json
from pathlib import Path

from DataQuery.runtime_paths import load_repo_env, repo_root
from DataQuery.integrations.business_knowledge import BusinessKnowledgeConfig, PgVectorKnowledgeStore, load_chunks, write_chunks


async def run(args):
    if args.command in {'chunk','index'}:
        source = Path(args.source).resolve()
        chunks = load_chunks(source)
        output = Path(args.output).resolve() if args.output else source.parent/'chunks.jsonl'
        write_chunks(chunks, output)
        print(json.dumps({'chunk_file':str(output),'chunks':len(chunks),'max_chars':max(len(c.content) for c in chunks)},ensure_ascii=False))
        if args.command == 'chunk':
            return
    store = PgVectorKnowledgeStore(BusinessKnowledgeConfig.from_env())
    if args.command == 'index':
        print(json.dumps(await store.index(chunks), ensure_ascii=False))
    elif args.command == 'migrate':
        # Populate lexical columns from stored text; no embedding API calls.
        await asyncio.to_thread(store._initialize)
        print(json.dumps(await store.status(), ensure_ascii=False))
    elif args.command == 'status':
        print(json.dumps(await store.status(), ensure_ascii=False))
    elif args.command == 'search':
        hits = await store.search(args.query, args.groups)
        print(json.dumps([{'id':h.id,'title':h.title,'similarity':h.similarity,
                           'rrf_score':h.rrf_score,'retrieval_sources':list(h.retrieval_sources),
                           'vector_rank':h.vector_rank,'keyword_rank':h.keyword_rank,'keyword_score':h.keyword_score,
                           'source':h.metadata.get('source'),
                           'review_status':h.metadata.get('review_status'),'content':h.content} for h in hits],ensure_ascii=False,indent=2))


def main():
    load_repo_env()
    parser=argparse.ArgumentParser(description='Business knowledge RAG: BGE + field/keyword retrieval with RRF')
    commands=parser.add_subparsers(dest='command',required=True)
    for name in ['chunk','index']:
        command=commands.add_parser(name)
        command.add_argument('--source',default=str(repo_root()/'knowledge_base/adventureworks/rag_documents.jsonl'))
        command.add_argument('--output')
    commands.add_parser('status')
    commands.add_parser('migrate', help='Add/backfill GIN keyword indexes without re-embedding')
    search=commands.add_parser('search')
    search.add_argument('query')
    search.add_argument('--groups',nargs='+',default=['admin'])
    args=parser.parse_args()
    try:
        asyncio.run(run(args))
    except Exception as exc:
        # Do not echo provider responses or database connection parameters.
        parser.exit(1, f'Business knowledge operation failed: {type(exc).__name__}\n')


if __name__=='__main__':
    main()
