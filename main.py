import asyncio
import json
from aiogram import Bot, Dispatcher, F
from aiogram.filters import CommandStart
from aiogram.types import Message, CallbackQuery, InlineKeyboardMarkup, InlineKeyboardButton
from aiogram.fsm.context import FSMContext
from aiogram.fsm.storage.memory import MemoryStorage
import aiohttp

from apis import BASE_URL, BOT_TOKEN
from states import OrderStates

    
cart = {}

categories_cache = []
products_cache = []

# function for working with API
async def fetch_categories():
    global categories_cache
    async with aiohttp.ClientSession() as session:
        async with session.get(f'{BASE_URL}/products/categories') as response:
            if response.status == 200:
                categories_cache = await response.json()
                return categories_cache
            return []

async def fetch_products_by_category(category):
    # take all products by category
    async with aiohttp.ClientSession() as session:
        async with session.get(f'{BASE_URL}/products/category/{category}') as response:
            if response.status == 200:
                data = await response.json()
                return data.get('products', [])
            return []

async def fetch_products_by_id(product_id):
    async with aiohttp.ClientSession() as session:
        async with session.get(f'{BASE_URL}/products/{product_id}') as response:
            if response.status == 200:
                return await response.json()
            return None
        
async def search_products(query):
    async with aiohttp.ClientSession() as session:
        async with session.get(f'{BASE_URL}/products/search?q={query}') as response:
            if response.status == 200:
                data = await response.json()
                return data.get('products', [])
            return []
        
        # Keyboards
def get_categories_keyboard():
    buttons = []
    for i, category in enumerate(categories_cache[:20]):
        cat_name = category.replace('-', ' ').title()
        buttons.append([InlineKeyboardButton(
            text=cat_name,
            callback_data=f'cat_{category}'
        )])
    buttons.append([InlineKeyboardButton(text='Cart', callback_data='view_cart')])
    return InlineKeyboardMarkup(inline_keyboard=buttons)

def get_products_keyboard(products, category):
    buttons = []
    for product in products[:15]:
        buttons.append([InlineKeyboardButton(
            text=f'{product['title'][:30]}- ${product['price']}',
            callback_data=f'prod_{product["id"]}'
        )])
    buttons.append([InlineKeyboardButton(text='Back to Categories', callback_data='back_to_categories')])
    return InlineKeyboardMarkup(inline_keyboard=buttons)

# datails of products

def get_product_detail_keyboard(product_id):
    buttons = [
        [InlineKeyboardButton(text='Добавить в корзину', callback_data=f'add_{product_id}')],
        [InlineKeyboardButton(text='Назад к товарам', callback_data=f'back_to_products')],
    ]
    return InlineKeyboardMarkup(inline_keyboard=buttons)


def get_cart_keyboard():
    buttons = [
        [InlineKeyboardButton(text='Оформить заказ', callback_data='checkout')],
        [InlineKeyboardButton(text='Очистить корзину', callback_data='clear_cart')],
        [InlineKeyboardButton(text='Продолжить покупки', callback_data='back_to_categories')]
    ]
    return InlineKeyboardMarkup(inline_keyboard=buttons)

async def cmd_start(message: Message, state: FSMContext):
    
    await state.clear()
    await message.answer('Загружаю категории...')
    await fetch_categories()
    if not categories_cache:
        await message.answer('Не удалось загрузить категории. Попробуйте позже.')
        return
    await message.answer('Выберите категорию:', reply_markup=get_categories_keyboard())
    
async def show_category(callback: CallbackQuery, state: FSMContext):
    category = callback.data.split('_', 1)[1]
    
    await callback.message.edit_text('Загружаю продукты...')
    
    products = await fetch_products_by_category(category)
    
    if not products:
        await callback.message.edit_text(
            'Товары не найдены в этой категории.',
            reply_markup=InlineKeyboardMarkup(
                inline_keyboard=[
                    [InlineKeyboardButton(text='Назад к категориям', callback_data='back_to_categories')]
                ]
            )
        )
        return
    
    await state.update_data(selected_category=category, current_products=products)
    
    cat_name = category.replace('-', ' ').title()
    await callback.message.edit_text(
        f'Категория: {cat_name}\nНайдено товаров: {len(products)} \nВыберите продукт:',
        reply_markup=get_products_keyboard(products, category)
    )
    await callback.answer()
    
    
    # SHOW PRODUCT
async def show_product(callback: CallbackQuery, state: FSMContext):
    product_id = int(callback.data.split('_')[1])
    
    await callback.message.edit_text('Загруживаю информацию о товаре...')
    
    product = await fetch_products_by_id(product_id)
    
    if not product:
        await callback.answer('Товар не найден', show_alert=True)
        return
    await state.update_data(current_product=product)
    
    # Сформировать текст с информацией о товаре
    description = product.get('description', 'Описание отсутствует')
    if len(description) > 200:
        description = description[:200] + '...'
        
    rating = product.get('rating', 0)
    stock = product.get('stock', 0)
    discount = product.get('discountPercentage', 0)
    
    text = f'{product['title']}\n\n'
    text += f'Цена: ${product['price']}'
    
    if discount > 0:
        text += f'(-{discount}%)'
        
    text += f'\nРейтинг: {rating}/5\n'
    text += f'\В Наличии: {stock} шт.\n\n'
    text += f'{description}'
    
    await callback.message.edit_text(
        text,
        reply_markup=get_product_detail_keyboard(product_id)
    )
    await callback.answer()

async def add_to_cart(callback: CallbackQuery, state: FSMContext):
    
    product_id = int(callback.data.split('_')[1])
    user_id = callback.from_user.id
    
    product = await fetch_products_by_id(product_id)
    
    if not product:
        await callback.answer('Товар не найден.', show_alert=True)
        return
    
    if user_id not in cart:
        cart[user_id] = []
        
    existing = next((item for item in cart[user_id] if item[0]['id'] == product_id), None)
    if existing:
        cart[user_id].remove(existing)
        cart[user_id].append((product, existing[1] + 1))
    else:
        cart[user_id].append((product, 1))
        
    await callback.answer(f'{product['title']} Добавлен в корзину!', show_alert=True)

async def view_cart(callback: CallbackQuery):
    user_id = callback.from_user.id
    
    if user_id not in cart or not cart[user_id]:
        await callback.answer('Ваша корзина пуста', show_alert=True)
        return
    
    total = 0
    cart_text = 'Ваша корзина:\n\n'
    
    for product, quantity in cart[user_id]:
        subtotal = product['price'] * quantity
        total += subtotal
        cart_text += f' {product['title'][:30]}\n'
        cart_text += f' ${product['price']} x {quantity} = #{subtotal:.2f}\n\n'
    cart_text += f'Итого: ${total:.2f}'
    
    await callback.message.edit_text(cart_text, reply_markup=get_cart_keyboard())
    await callback.answer()
    
async def clear_cart(callback: CallbackQuery):
    user_id = callback.from_user.id
    cart[user_id] = []
    await callback.answer('Корзина очищена', show_alert=True)
    await callback.message.edit_text(
        'Выберите категорию товаров: ',
        reply_markup=get_categories_keyboard()
    )
