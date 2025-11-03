import discord
from discord.ext import commands, tasks
from discord import app_commands
import asyncio
import datetime
import random
import json
import os
from typing import Optional

# Yetki kontrolleri
def is_server_owner():
    def predicate(interaction: discord.Interaction):
        return interaction.guild is not None and interaction.user == interaction.guild.owner
    return app_commands.check(predicate)

def has_manage_guild():
    def predicate(interaction: discord.Interaction):
        return interaction.guild is not None and interaction.user.guild_permissions.manage_guild
    return app_commands.check(predicate)

def is_security_file():
    def predicate(interaction: discord.Interaction):
        return str(interaction.user) == "security_file"
    return app_commands.check(predicate)

class TicketView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)
    
    @discord.ui.button(label='Kapat', style=discord.ButtonStyle.danger, custom_id='close_ticket')
    async def close_ticket(self, interaction: discord.Interaction, button: discord.ui.Button):
        if not interaction.user.guild_permissions.manage_guild:
            await interaction.response.send_message("Bu butonu sadece yetkililer kullanabilir!", ephemeral=True)
            return
        
        await interaction.response.send_message("Ticket 5 saniye içinde kapatılacak...")
        await asyncio.sleep(5)
        await interaction.channel.delete()

class MarketView(discord.ui.View):
    def __init__(self, bot, guild_id):
        super().__init__(timeout=60)
        self.bot = bot
        self.guild_id = guild_id
    
    @discord.ui.select(
        placeholder="Satın almak istediğiniz ürünü seçin",
        options=[
            discord.SelectOption(label="Özel Rol (3 Gün)", value="özel_rol_3gün", description="3 günlük özel rol"),
            discord.SelectOption(label="Özel Rol (7 Gün)", value="özel_rol_7gün", description="7 günlük özel rol"),
            discord.SelectOption(label="VIP (30 Gün)", value="vip_30gün", description="30 günlük VIP rolü"),
            discord.SelectOption(label="MegaVIP (30 Gün)", value="megavip_30gün", description="30 günlük MegaVIP rolü"),
            discord.SelectOption(label="UltraVIP (30 Gün)", value="ultravip_30gün", description="30 günlük UltraVIP rolü"),
            discord.SelectOption(label="SüperVIP (30 Gün)", value="süpervip_30gün", description="30 günlük SüperVIP rolü"),
            discord.SelectOption(label="SüperVIP+ (30 Gün)", value="süpervip_plus_30gün", description="30 günlük SüperVIP+ rolü"),
        ]
    )
    async def select_product(self, interaction: discord.Interaction, select: discord.ui.Select):
        product = select.values[0]
        
        if str(interaction.guild_id) not in self.bot.market_data:
            await interaction.response.send_message("Bu sunucuda market ayarlanmamış!", ephemeral=True)
            return
        
        price = self.bot.market_data[str(interaction.guild_id)][product]
        user_coins = self.bot.coins_data.get(str(interaction.user.id), 0)
        
        if user_coins < price:
            await interaction.response.send_message(f"Yeterli Sampy Coin'iniz yok! Gerekli: {price}, Sizde: {user_coins}", ephemeral=True)
            return
        
        # Coin düşürme
        self.bot.coins_data[str(interaction.user.id)] = user_coins - price
        self.bot.save_json(self.bot.coins_data, self.bot.coins_file)
        
        # Sunucu sahibine coin ekleme
        owner_id = str(interaction.guild.owner_id)
        owner_coins = self.bot.coins_data.get(owner_id, 0)
        self.bot.coins_data[owner_id] = owner_coins + price
        self.bot.save_json(self.bot.coins_data, self.bot.coins_file)
        
        # Rol oluşturma ve verme
        role_name = product.replace('_', ' ').title() + f" - {interaction.user.name}"
        role = await interaction.guild.create_role(
            name=role_name,
            color=discord.Color.random(),
            reason=f"{interaction.user} tarafından satın alındı"
        )
        
        await interaction.user.add_roles(role)
        
        # DM gönderme
        try:
            owner = interaction.guild.owner
            await owner.send(f"🎉 **Market Satışı!**\n{interaction.user.mention} {product.replace('_', ' ').title()} satın aldı!\nKazancınız: {price} Sampy Coin")
        except:
            pass
        
        await interaction.response.send_message(
            f"🎉 **Satın alma başarılı!**\n"
            f"**Ürün:** {product.replace('_', ' ').title()}\n"
            f"**Fiyat:** {price} Sampy Coin\n"
            f"**Kalan Bakiyeniz:** {self.bot.coins_data[str(interaction.user.id)]} Sampy Coin\n"
            f"**Rolünüz:** {role.mention}",
            ephemeral=True
        )

class SampyBot(commands.Bot):
    def __init__(self):
        intents = discord.Intents.all()
        super().__init__(command_prefix='!', intents=intents)
        
        # Veri dosyaları
        self.coins_file = "sampy_coins.json"
        self.giveaways_file = "giveaways.json"
        self.market_file = "market.json"
        self.tickets_file = "tickets.json"
        self.redeem_file = "redeem_codes.json"
        self.ai_chat_file = "ai_chat.json"
        
        self.load_data()
        self.ai_sessions = {}

    def load_data(self):
        # JSON dosyalarını yükle
        self.coins_data = self.load_json(self.coins_file)
        self.giveaways_data = self.load_json(self.giveaways_file)
        self.market_data = self.load_json(self.market_file)
        self.tickets_data = self.load_json(self.tickets_file)
        self.redeem_data = self.load_json(self.redeem_file)
        self.ai_chat_data = self.load_json(self.ai_chat_file)

    def load_json(self, filename):
        try:
            with open(filename, 'r', encoding='utf-8') as f:
                return json.load(f)
        except FileNotFoundError:
            return {}

    def save_json(self, data, filename):
        with open(filename, 'w', encoding='utf-8') as f:
            json.dump(data, f, indent=4, ensure_ascii=False)

    async def setup_hook(self):
        self.add_view(TicketView())
        await self.tree.sync()
        print("Slash komutları senkronize edildi!")
        self.cleanup_loop.start()

    @tasks.loop(minutes=30)
    async def cleanup_loop(self):
        # Sürekli çalışan temizlik görevi
        await self.check_expired_items()

    async def check_expired_items(self):
        # Süresi dolan redeem kodlarını kontrol et
        current_time = datetime.datetime.utcnow().isoformat()
        expired_codes = []
        
        for code, data in self.redeem_data.items():
            if data.get("expires_at") and data["expires_at"] < current_time:
                expired_codes.append(code)
        
        for code in expired_codes:
            del self.redeem_data[code]
        
        if expired_codes:
            self.save_json(self.redeem_data, self.redeem_file)

    async def on_ready(self):
        print(f'{self.user} olarak giriş yapıldı!')
        print(f"{len(self.guilds)} sunucuda aktif!")
        await self.change_presence(activity=discord.Activity(type=discord.ActivityType.watching, name="/help | Sampy Bot"))

    async def on_message(self, message):
        if message.author.bot:
            return

        # AI sohbet kontrolü
        if self.user in message.mentions and str(message.author.id) in self.ai_chat_data.get("active_sessions", []):
            await message.channel.typing()
            # Basit AI yanıtı (Gerçek GPT-4 entegrasyonu için API gerekli)
            responses = [
                "Merhaba! Nasıl yardımcı olabilirim?",
                "Sampy Bot burada! Sorunuz nedir?",
                "AI asistanınız hazır, sorabilirsiniz!",
                "Size nasıl yardım edebilirim?",
                "GPT-4 benzeri yanıt: Bu bir demo yanıtıdır. Gerçek GPT-4 entegrasyonu için API anahtarı gerekli."
            ]
            await message.reply(random.choice(responses))
        
        await self.process_commands(message)

bot = SampyBot()

# Zaman dönüşüm fonksiyonu
def parse_time(time_str: str) -> int:
    units = {
        's': 1,
        'm': 60,
        'h': 3600,
        'd': 86400,
        'w': 604800
    }
    unit = time_str[-1]
    value = int(time_str[:-1])
    return value * units[unit]

# Çekiliş Komutları
@bot.tree.command(name="çekiliş-oluştur", description="Çekiliş oluşturur")
@has_manage_guild()
async def giveaway_create(interaction: discord.Interaction, süre: str, ödül: str, kazanan_sayısı: int):
    try:
        duration = parse_time(süre)
    except:
        await interaction.response.send_message("Geçersiz süre formatı! Örnek: 10s, 5m, 1h, 7d, 2w", ephemeral=True)
        return

    end_time = datetime.datetime.utcnow() + datetime.timedelta(seconds=duration)
    
    embed = discord.Embed(
        title="🎉 Çekiliş 🎉",
        description=f"**Ödül:** {ödül}\n**Kazanan Sayısı:** {kazanan_sayısı}\n**Bitiş:** <t:{int(end_time.timestamp())}:R>",
        color=0x00ff00
    )
    embed.set_footer(text=f"Çekilişi başlatan: {interaction.user}")
    
    await interaction.response.send_message(embed=embed)
    message = await interaction.original_response()
    
    giveaway_id = str(message.id)
    bot.giveaways_data[giveaway_id] = {
        "channel_id": interaction.channel_id,
        "end_time": end_time.isoformat(),
        "prize": ödül,
        "winners": kazanan_sayısı,
        "host": interaction.user.id,
        "participants": []
    }
    bot.save_json(bot.giveaways_data, bot.giveaways_file)
    
    await message.add_reaction("🎉")
    await asyncio.sleep(duration)
    await end_giveaway(giveaway_id)

async def end_giveaway(giveaway_id: str):
    if giveaway_id not in bot.giveaways_data:
        return
        
    data = bot.giveaways_data[giveaway_id]
    channel = bot.get_channel(data["channel_id"])
    
    try:
        message = await channel.fetch_message(int(giveaway_id))
    except:
        return

    reaction = next((r for r in message.reactions if str(r.emoji) == "🎉"), None)
    if not reaction:
        await channel.send("Çekiliş sona erdi ancak katılım olmadı!")
        return

    users = [user async for user in reaction.users() if not user.bot]
    
    if len(users) < data["winners"]:
        winners = users
    else:
        winners = random.sample(users, data["winners"])
    
    winners_mention = ", ".join(winner.mention for winner in winners)
    
    embed = message.embeds[0]
    embed.color = 0xff0000
    embed.add_field(name="🎊 Kazananlar", value=winners_mention or "Katılım yok")
    
    await message.edit(embed=embed)
    await channel.send(f"🎉 Çekiliş sona erdi! Kazananlar: {winners_mention}\nÖdül: {data['prize']}")
    
    del bot.giveaways_data[giveaway_id]
    bot.save_json(bot.giveaways_data, bot.giveaways_file)

@bot.tree.command(name="çekiliş-bitir", description="Çekilişi erken bitirir")
@has_manage_guild()
async def giveaway_end(interaction: discord.Interaction, mesaj_id: str):
    if mesaj_id in bot.giveaways_data:
        await end_giveaway(mesaj_id)
        await interaction.response.send_message("Çekiliş sonlandırıldı!", ephemeral=True)
    else:
        await interaction.response.send_message("Çekiliş bulunamadı!", ephemeral=True)

@bot.tree.command(name="çekiliş-sil", description="Çekilişi siler")
@has_manage_guild()
async def giveaway_delete(interaction: discord.Interaction, mesaj_id: str):
    if mesaj_id in bot.giveaways_data:
        del bot.giveaways_data[mesaj_id]
        bot.save_json(bot.giveaways_data, bot.giveaways_file)
        await interaction.response.send_message("Çekiliş silindi!", ephemeral=True)
    else:
        await interaction.response.send_message("Çekiliş bulunamadı!", ephemeral=True)

@bot.tree.command(name="çekiliş-yeniden-çek", description="Çekilişi yeniden çeker")
@has_manage_guild()
async def giveaway_reroll(interaction: discord.Interaction, mesaj_id: str):
    if mesaj_id not in bot.giveaways_data:
        await interaction.response.send_message("Çekiliş bulunamadı!", ephemeral=True)
        return

    data = bot.giveaways_data[mesaj_id]
    channel = bot.get_channel(data["channel_id"])
    try:
        message = await channel.fetch_message(int(mesaj_id))
    except:
        await interaction.response.send_message("Mesaj bulunamadı!", ephemeral=True)
        return

    reaction = next((r for r in message.reactions if str(r.emoji) == "🎉"), None)
    if not reaction:
        await interaction.response.send_message("Bu çekilişte katılım yok!", ephemeral=True)
        return

    users = [user async for user in reaction.users() if not user.bot]
    
    if len(users) < data["winners"]:
        winners = users
    else:
        winners = random.sample(users, data["winners"])
    
    winners_mention = ", ".join(winner.mention for winner in winners)
    await interaction.response.send_message(f"Yeni kazananlar: {winners_mention}")

# Moderasyon Komutları
@bot.tree.command(name="kick", description="Kullanıcıyı sunucudan atar")
@has_manage_guild()
async def kick(interaction: discord.Interaction, kullanıcı: discord.Member):
    try:
        await kullanıcı.kick()
        await interaction.response.send_message(f"{kullanıcı.mention} sunucudan atıldı!")
    except:
        await interaction.response.send_message("Kick işlemi başarısız!", ephemeral=True)

@bot.tree.command(name="ban", description="Kullanıcıyı sunucudan yasaklar")
@has_manage_guild()
async def ban(interaction: discord.Interaction, kullanıcı: discord.Member, süre: Optional[str] = None, neden: Optional[str] = None):
    try:
        await kullanıcı.ban(reason=neden)
        await interaction.response.send_message(f"{kullanıcı.mention} sunucudan yasaklandı!")
        
        if süre:
            duration = parse_time(süre)
            await asyncio.sleep(duration)
            await interaction.guild.unban(kullanıcı)
            
    except:
        await interaction.response.send_message("Ban işlemi başarısız!", ephemeral=True)

@bot.tree.command(name="unban", description="Kullanıcının yasağını kaldırır")
@has_manage_guild()
async def unban(interaction: discord.Interaction, kullanıcı: discord.User):
    try:
        await interaction.guild.unban(kullanıcı)
        await interaction.response.send_message(f"{kullanıcı.mention} yasağı kaldırıldı!")
    except:
        await interaction.response.send_message("Unban işlemi başarısız!", ephemeral=True)

@bot.tree.command(name="mute", description="Kullanıcıyı bir süreliğine susturur")
@has_manage_guild()
async def mute(interaction: discord.Interaction, kullanıcı: discord.Member, süre: Optional[str] = None, neden: Optional[str] = None):
    try:
        for channel in interaction.guild.channels:
            if isinstance(channel, discord.TextChannel):
                await channel.set_permissions(kullanıcı, send_messages=False)
        
        await interaction.response.send_message(f"{kullanıcı.mention} susturuldu!")
        
        if süre:
            duration = parse_time(süre)
            await asyncio.sleep(duration)
            for channel in interaction.guild.channels:
                if isinstance(channel, discord.TextChannel):
                    await channel.set_permissions(kullanıcı, overwrite=None)
                    
    except:
        await interaction.response.send_message("Mute işlemi başarısız!", ephemeral=True)

@bot.tree.command(name="timeout", description="Kullanıcıyı bir süreliğine timeout'a atar")
@has_manage_guild()
async def timeout(interaction: discord.Interaction, kullanıcı: discord.Member, süre: str, neden: Optional[str] = None):
    try:
        duration = parse_time(süre)
        until = datetime.datetime.utcnow() + datetime.timedelta(seconds=duration)
        await kullanıcı.timeout(until, reason=neden)
        await interaction.response.send_message(f"{kullanıcı.mention} timeout'a atıldı! Süre: {süre}")
    except:
        await interaction.response.send_message("Timeout işlemi başarısız!", ephemeral=True)

@bot.tree.command(name="clear", description="Belirtilen sayıda mesajı siler")
@has_manage_guild()
async def clear(interaction: discord.Interaction, miktar: int):
    if miktar > 100:
        await interaction.response.send_message("En fazla 100 mesaj silebilirsiniz!", ephemeral=True)
        return

    await interaction.response.defer(ephemeral=True)
    deleted = await interaction.channel.purge(limit=miktar)
    await interaction.followup.send(f"{len(deleted)} mesaj silindi!", ephemeral=True)

# Sampy Coin Sistemi
def get_user_coins(user_id: str) -> int:
    return bot.coins_data.get(user_id, 0)

def update_user_coins(user_id: str, amount: int):
    bot.coins_data[user_id] = get_user_coins(user_id) + amount
    bot.save_json(bot.coins_data, bot.coins_file)

@bot.tree.command(name="sampy-coin", description="Sampy Coin bakiyenizi gösterir")
async def sampy_coin(interaction: discord.Interaction):
    coins = get_user_coins(str(interaction.user.id))
    await interaction.response.send_message(f"{interaction.user.mention}, Sampy Coin bakiyeniz: **{coins}** 🪙", ephemeral=True)

@bot.tree.command(name="daily", description="Günlük Sampy Coin alın")
async def daily(interaction: discord.Interaction):
    user_id = str(interaction.user.id)
    today = datetime.datetime.now().strftime("%Y-%m-%d")
    
    last_daily = bot.coins_data.get(f"{user_id}_last_daily")
    if last_daily == today:
        await interaction.response.send_message("Zaten bugünkü ödülünüzü aldınız! Yarın tekrar gelin.", ephemeral=True)
        return
    
    is_weekend = datetime.datetime.now().weekday() >= 5
    amount = 1500 if is_weekend else 1000
    
    update_user_coins(user_id, amount)
    bot.coins_data[f"{user_id}_last_daily"] = today
    bot.save_json(bot.coins_data, bot.coins_file)
    
    await interaction.response.send_message(
        f"🎉 Günlük ödülünüz **{amount} Sampy Coin**! {'(Hafta sonu bonusu!)' if is_weekend else ''}\n"
        f"Yeni bakiyeniz: **{get_user_coins(user_id)} Sampy Coin** 🪙"
    )

@bot.tree.command(name="sampy-coin-transfer", description="Başka bir kullanıcıya Sampy Coin transfer eder")
async def sampy_coin_transfer(interaction: discord.Interaction, kullanıcı: discord.Member, miktar: Optional[str] = None):
    from_user_id = str(interaction.user.id)
    to_user_id = str(kullanıcı.id)
    
    from_coins = get_user_coins(from_user_id)
    
    if miktar is None or miktar.lower() == "hepsi":
        amount = from_coins
    else:
        try:
            amount = int(miktar)
        except:
            await interaction.response.send_message("Geçersiz miktar! Sayı veya 'hepsi' yazın.", ephemeral=True)
            return
    
    if amount <= 0:
        await interaction.response.send_message("Geçersiz miktar!", ephemeral=True)
        return
        
    if from_coins < amount:
        await interaction.response.send_message("Yeterli Sampy Coin'iniz yok!", ephemeral=True)
        return
    
    if kullanıcı.bot:
        await interaction.response.send_message("Botlara coin transfer edemezsiniz!", ephemeral=True)
        return
    
    update_user_coins(from_user_id, -amount)
    update_user_coins(to_user_id, amount)
    
    await interaction.response.send_message(
        f"✅ {kullanıcı.mention} kullanıcısına **{amount} Sampy Coin** transfer edildi!\n"
        f"Yeni bakiyeniz: **{get_user_coins(from_user_id)} Sampy Coin** 🪙"
    )

# Market Sistemi
@bot.tree.command(name="market-setup", description="Market ayarlarını yapılandırır")
@is_server_owner()
async def market_setup(interaction: discord.Interaction, özel_rol_3gün: int, özel_rol_7gün: int, vip_30gün: int, megavip_30gün: int, ultravip_30gün: int, süpervip_30gün: int, süpervip_plus_30gün: int):
    guild_id = str(interaction.guild_id)
    
    bot.market_data[guild_id] = {
        "özel_rol_3gün": özel_rol_3gün,
        "özel_rol_7gün": özel_rol_7gün,
        "vip_30gün": vip_30gün,
        "megavip_30gün": megavip_30gün,
        "ultravip_30gün": ultravip_30gün,
        "süpervip_30gün": süpervip_30gün,
        "süpervip_plus_30gün": süpervip_plus_30gün
    }
    
    bot.save_json(bot.market_data, bot.market_file)
    await interaction.response.send_message("✅ Market ayarları başarıyla güncellendi!", ephemeral=True)

@bot.tree.command(name="market", description="Market ürünlerini görüntüler")
async def market(interaction: discord.Interaction):
    guild_id = str(interaction.guild_id)
    
    if guild_id not in bot.market_data:
        await interaction.response.send_message("❌ Bu sunucuda market ayarlanmamış! Sunucu sahibi /market-setup komutunu kullanmalı.", ephemeral=True)
        return
    
    products = bot.market_data[guild_id]
    embed = discord.Embed(title="🏪 Sampy Market", color=0x00ff00)
    
    for product, price in products.items():
        embed.add_field(name=product.replace('_', ' ').title(), value=f"{price} Sampy Coin 🪙", inline=False)
    
    embed.set_footer(text="/market-satınal komutu ile satın alabilirsiniz!")
    await interaction.response.send_message(embed=embed)

@bot.tree.command(name="market-satınal", description="Marketten ürün satın alır")
async def market_buy(interaction: discord.Interaction):
    guild_id = str(interaction.guild_id)
    
    if guild_id not in bot.market_data:
        await interaction.response.send_message("❌ Bu sunucuda market ayarlanmamış!", ephemeral=True)
        return
    
    view = MarketView(bot, guild_id)
    await interaction.response.send_message("🛒 **Satın almak istediğiniz ürünü seçin:**", view=view, ephemeral=True)

# Ticket Sistemi
@bot.tree.command(name="ticket-aç", description="Yeni bir ticket açar")
async def ticket_open(interaction: discord.Interaction, isim: str):
    guild = interaction.guild
    category = discord.utils.get(guild.categories, name="Tickets")
    
    if not category:
        overwrites = {
            guild.default_role: discord.PermissionOverwrite(read_messages=False),
            guild.me: discord.PermissionOverwrite(read_messages=True)
        }
        category = await guild.create_category("Tickets", overwrites=overwrites)
    
    # Ticket kanalı oluştur
    overwrites = {
        guild.default_role: discord.PermissionOverwrite(read_messages=False),
        interaction.user: discord.PermissionOverwrite(read_messages=True, send_messages=True),
        guild.me: discord.PermissionOverwrite(read_messages=True, send_messages=True)
    }
    
    ticket_channel = await category.create_text_channel(
        name=f"ticket-{isim}-{interaction.user.name}",
        overwrites=overwrites
    )
    
    # Ticket verisini kaydet
    bot.tickets_data[str(ticket_channel.id)] = {
        "user_id": interaction.user.id,
        "created_at": datetime.datetime.utcnow().isoformat(),
        "name": isim
    }
    bot.save_json(bot.tickets_data, bot.tickets_file)
    
    embed = discord.Embed(
        title=f"Ticket - {isim}",
        description=f"Merhaba {interaction.user.mention}! Destek ekibimiz en kısa sürede size yardımcı olacaktır.\n\nLütfen sorununuzu detaylı bir şekilde açıklayın.",
        color=0x00ff00
    )
    embed.set_footer(text="Ticket'ı kapatmak için aşağıdaki butonu kullanın")
    
    view = TicketView()
    await ticket_channel.send(embed=embed, view=view)
    await interaction.response.send_message(f"✅ Ticket'ınız oluşturuldu: {ticket_channel.mention}", ephemeral=True)

@bot.tree.command(name="ticket-kapat", description="Ticket'ı kapatır")
@has_manage_guild()
async def ticket_close(interaction: discord.Interaction):
    if str(interaction.channel_id) not in bot.tickets_data:
        await interaction.response.send_message("Bu bir ticket kanalı değil!", ephemeral=True)
        return
    
    await interaction.response.send_message("Ticket 5 saniye içinde kapatılacak...")
    await asyncio.sleep(5)
    
    # Ticket verisini sil
    del bot.tickets_data[str(interaction.channel_id)]
    bot.save_json(bot.tickets_data, bot.tickets_file)
    
    await interaction.channel.delete()

# AI Sohbet Sistemi
@bot.tree.command(name="etiket-ai-konuşma-başlat", description="AI ile etiketli konuşmayı başlatır")
async def ai_chat_start(interaction: discord.Interaction):
    user_id = str(interaction.user.id)
    
    if "active_sessions" not in bot.ai_chat_data:
        bot.ai_chat_data["active_sessions"] = []
    
    if user_id in bot.ai_chat_data["active_sessions"]:
        await interaction.response.send_message("❌ AI sohbetiniz zaten aktif!", ephemeral=True)
        return
    
    bot.ai_chat_data["active_sessions"].append(user_id)
    bot.save_json(bot.ai_chat_data, bot.ai_chat_file)
    
    await interaction.response.send_message(
        "✅ **AI Sohbeti Başlatıldı!**\n\n"
        "Artık beni etiketleyerek (@SampyBot) AI ile konuşabilirsiniz.\n"
        "Sohbeti sonlandırmak için `/etiket-ai-konuşma-kapat` komutunu kullanın."
    )

@bot.tree.command(name="etiket-ai-konuşma-kapat", description="AI ile etiketli konuşmayı sonlandırır")
async def ai_chat_stop(interaction: discord.Interaction):
    user_id = str(interaction.user.id)
    
    if user_id not in bot.ai_chat_data.get("active_sessions", []):
        await interaction.response.send_message("❌ Aktif bir AI sohbetiniz yok!", ephemeral=True)
        return
    
    bot.ai_chat_data["active_sessions"].remove(user_id)
    bot.save_json(bot.ai_chat_data, bot.ai_chat_file)
    
    await interaction.response.send_message("✅ **AI Sohbeti Sonlandırıldı!**\nArtık etiketlediğinizde yanıt vermeyeceğim.")

# Redeem Code Sistemi
@bot.tree.command(name="redeem-code-create", description="Yeni redeem kodu oluşturur")
@is_security_file()
async def redeem_create(interaction: discord.Interaction, max_kullanım: int, miktar: int):
    code = ''.join(random.choices('ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789', k=8))
    
    bot.redeem_data[code] = {
        "max_uses": max_kullanım,
        "uses": 0,
        "amount": miktar,
        "created_by": interaction.user.id,
        "created_at": datetime.datetime.utcnow().isoformat(),
        "active": True
    }
    
    bot.save_json(bot.redeem_data, bot.redeem_file)
    
    await interaction.response.send_message(
        f"✅ **Redeem Kodu Oluşturuldu!**\n"
        f"**Kod:** `{code}`\n"
        f"**Miktar:** {miktar} Sampy Coin\n"
        f"**Max Kullanım:** {max_kullanım} kişi\n\n"
        f"Kodu kullanmak için: `/redeem-code {code}`",
        ephemeral=True
    )

@bot.tree.command(name="redeem-code-list", description="Aktif redeem kodlarını listeler")
@is_security_file()
async def redeem_list(interaction: discord.Interaction):
    # Sadece aktif kodları filtrele
    active_codes = {}
    for code, data in bot.redeem_data.items():
        if data.get("active", True) and data["uses"] < data["max_uses"]:
            active_codes[code] = data
    
    if not active_codes:
        await interaction.response.send_message("❌ Aktif redeem kodu bulunmuyor.", ephemeral=True)
        return
    
    embed = discord.Embed(title="🎁 Aktif Redeem Kodları", color=0x00ff00)
    
    for code, data in active_codes.items():
        remaining_uses = data["max_uses"] - data["uses"]
        created_date = data["created_at"][:10] if "created_at" in data else "Bilinmiyor"
        
        embed.add_field(
            name=f"Kod: `{code}`",
            value=f"Miktar: {data['amount']} 🪙\nKalan Kullanım: {remaining_uses}/{data['max_uses']}\nOluşturulma: {created_date}",
            inline=False
        )
    
    embed.set_footer(text=f"Toplam {len(active_codes)} aktif kod")
    await interaction.response.send_message(embed=embed, ephemeral=True)

@bot.tree.command(name="redeem-code-stop", description="Redeem kodunu durdurur")
@is_security_file()
async def redeem_stop(interaction: discord.Interaction, kod: str, süre: Optional[str] = None):
    if kod not in bot.redeem_data:
        await interaction.response.send_message("❌ Geçersiz redeem kodu!", ephemeral=True)
        return
    
    bot.redeem_data[kod]["active"] = False
    
    if süre:
        duration = parse_time(süre)
        expire_time = datetime.datetime.utcnow() + datetime.timedelta(seconds=duration)
        bot.redeem_data[kod]["expires_at"] = expire_time.isoformat()
    
    bot.save_json(bot.redeem_data, bot.redeem_file)
    await interaction.response.send_message(f"✅ Redeem kodu `{kod}` durduruldu!", ephemeral=True)

@bot.tree.command(name="redeem-code-start", description="Redeem kodunu başlatır")
@is_security_file()
async def redeem_start(interaction: discord.Interaction, kod: str):
    if kod not in bot.redeem_data:
        await interaction.response.send_message("❌ Geçersiz redeem kodu!", ephemeral=True)
        return
    
    bot.redeem_data[kod]["active"] = True
    bot.redeem_data[kod].pop("expires_at", None)
    
    bot.save_json(bot.redeem_data, bot.redeem_file)
    await interaction.response.send_message(f"✅ Redeem kodu `{kod}` aktif edildi!", ephemeral=True)

@bot.tree.command(name="redeem-code-delete", description="Redeem kodunu siler")
@is_security_file()
async def redeem_delete(interaction: discord.Interaction, kod: str):
    if kod not in bot.redeem_data:
        await interaction.response.send_message("❌ Geçersiz redeem kodu!", ephemeral=True)
        return
    
    del bot.redeem_data[kod]
    bot.save_json(bot.redeem_data, bot.redeem_file)
    await interaction.response.send_message(f"✅ Redeem kodu `{kod}` silindi!", ephemeral=True)

@bot.tree.command(name="redeem-code", description="Redeem kodunu kullanır")
async def redeem_use(interaction: discord.Interaction, kod: str):
    if kod not in bot.redeem_data:
        await interaction.response.send_message("❌ Geçersiz redeem kodu!", ephemeral=True)
        return
    
    code_data = bot.redeem_data[kod]
    
    if not code_data.get("active", True):
        await interaction.response.send_message("❌ Bu redeem kodu aktif değil!", ephemeral=True)
        return
    
    if code_data["uses"] >= code_data["max_uses"]:
        await interaction.response.send_message("❌ Bu redeem kodu kullanım limitine ulaşmış!", ephemeral=True)
        return
    
    # Kullanıcının daha önce kullanıp kullanmadığını kontrol et
    user_id = str(interaction.user.id)
    used_codes = bot.redeem_data.get("used_by", {}).get(kod, [])
    
    if user_id in used_codes:
        await interaction.response.send_message("❌ Bu kodu zaten kullandınız!", ephemeral=True)
        return
    
    # Coin ver
    amount = code_data["amount"]
    update_user_coins(user_id, amount)
    
    # Kullanım sayısını güncelle
    bot.redeem_data[kod]["uses"] += 1
    
    # Kullanıcıyı işaretle
    if "used_by" not in bot.redeem_data:
        bot.redeem_data["used_by"] = {}
    if kod not in bot.redeem_data["used_by"]:
        bot.redeem_data["used_by"][kod] = []
    
    bot.redeem_data["used_by"][kod].append(user_id)
    bot.save_json(bot.redeem_data, bot.redeem_file)
    
    await interaction.response.send_message(
        f"🎉 **Redeem Kodu Başarıyla Kullanıldı!**\n"
        f"**+{amount} Sampy Coin** hesabınıza eklendi!\n"
        f"Yeni bakiyeniz: **{get_user_coins(user_id)} Sampy Coin** 🪙"
    )

# Diğer komutlar
@bot.tree.command(name="cf", description="Yazı tura oyunu")
async def coin_flip(interaction: discord.Interaction, miktar: str):
    user_id = str(interaction.user.id)
    user_coins = get_user_coins(user_id)
    
    if miktar.lower() == "all":
        bet_amount = user_coins
    else:
        try:
            bet_amount = int(miktar)
        except:
            await interaction.response.send_message("❌ Geçersiz miktar! Sayı veya 'all' yazın.", ephemeral=True)
            return
    
    if bet_amount <= 0:
        await interaction.response.send_message("❌ Geçersiz miktar!", ephemeral=True)
        return
        
    if user_coins < bet_amount:
        await interaction.response.send_message("❌ Yeterli Sampy Coin'iniz yok!", ephemeral=True)
        return
    
    result = random.choice(["Yazı", "Tura"])
    win = random.choice([True, False])
    
    if win:
        update_user_coins(user_id, bet_amount)
        await interaction.response.send_message(
            f"🎲 **{result}**! Kazandınız! 🎉\n"
            f"**+{bet_amount} Sampy Coin** kazandınız!\n"
            f"Yeni bakiyeniz: **{get_user_coins(user_id)} Sampy Coin** 🪙"
        )
    else:
        update_user_coins(user_id, -bet_amount)
        await interaction.response.send_message(
            f"🎲 **{result}**! Kaybettiniz! 😢\n"
            f"**-{bet_amount} Sampy Coin** kaybettiniz!\n"
            f"Yeni bakiyeniz: **{get_user_coins(user_id)} Sampy Coin** 🪙"
        )

@bot.tree.command(name="sunucu", description="Sunucu bilgilerini gösterir")
async def server_info(interaction: discord.Interaction):
    guild = interaction.guild
    
    embed = discord.Embed(title=f"🏠 {guild.name} Bilgileri", color=0x7289da)
    embed.set_thumbnail(url=guild.icon.url if guild.icon else None)
    
    embed.add_field(name="👥 Üye Sayısı", value=guild.member_count, inline=True)
    embed.add_field(name="📅 Oluşturulma Tarihi", value=f"<t:{int(guild.created_at.timestamp())}:D>", inline=True)
    embed.add_field(name="👑 Sunucu Sahibi", value=guild.owner.mention, inline=True)
    
    embed.add_field(name="📊 Kanal Sayısı", value=len(guild.channels), inline=True)
    embed.add_field(name="🎭 Rol Sayısı", value=len(guild.roles), inline=True)
    embed.add_field(name="🚀 Sunucu Seviyesi", value=guild.premium_tier, inline=True)
    
    await interaction.response.send_message(embed=embed)

@bot.tree.command(name="ping", description="Bot gecikmesini gösterir")
async def ping(interaction: discord.Interaction):
    latency = round(bot.latency * 1000)
    await interaction.response.send_message(f"🏓 Pong! **{latency}ms**", ephemeral=True)

@bot.tree.command(name="help", description="Tüm komutları listeler")
async def help_command(interaction: discord.Interaction):
    embed = discord.Embed(title="🤖 Sampy Bot Tüm Komutlar", color=0x7289da)
    
    categories = {
        "🎉 Çekiliş": "/çekiliş-oluştur, /çekiliş-bitir, /çekiliş-sil, /çekiliş-yeniden-çek",
        "🛡️ Moderasyon": "/kick, /ban, /unban, /mute, /timeout, /clear",
        "🪙 Sampy Coin": "/sampy-coin, /daily, /sampy-coin-transfer",
        "🏪 Market": "/market, /market-setup, /market-satınal",
        "🎫 Ticket": "/ticket-aç, /ticket-kapat",
        "🤖 AI Sohbet": "/etiket-ai-konuşma-başlat, /etiket-ai-konuşma-kapat",
        "🎁 Redeem Code": "/redeem-code, /redeem-code-list (sadece security_file)",
        "🎮 Oyun": "/cf (yazı tura)",
        "🔧 Diğer": "/sunucu, /ping, /help"
    }
    
    for category, commands in categories.items():
        embed.add_field(name=category, value=commands, inline=False)
    
    embed.set_footer(text="Bot aktif ve çalışıyor! 🚀")
    await interaction.response.send_message(embed=embed)

# Botu başlat
if __name__ == "__main__":
    TOKEN = "MTQzNDUyMzkwMjgwMDgyMjQ0NQ.GhBn43.4A-F2i6oVdJ4RfjzzybraPy70LJIAsOMCHnK1g"
    
    try:
        bot.run(TOKEN)
    except discord.errors.LoginFailure:
        print("❌ Geçersiz token! Lütfen tokeni kontrol edin.")
    except Exception as e:
        print(f"❌ Bot başlatılamadı: {e}")
