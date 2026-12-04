import logfire
from fastapi import FastAPI
from pydantic_ai import Agent
from pydantic_ai.models.test import TestModel

logfire.configure(service_name='twin-backend')

app = FastAPI()
logfire.instrument_fastapi(app)
logfire.instrument_pydantic_ai()

agent = Agent(TestModel(), name='twin-assistant')


@app.get('/items/{item_id}')
def get_item(item_id: int):
    logfire.info('Fetched item {item_id}', item_id=item_id)
    return {'item_id': item_id, 'name': f'item-{item_id}'}


@app.post('/agent')
async def run_agent(prompt: str = 'Say hello from twin-backend'):
    result = await agent.run(prompt)
    return {'output': result.output}
