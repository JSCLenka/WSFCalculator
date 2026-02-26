import streamlit as st
import random
import time

# ==========================================
# 第一部分：核心物理引擎 (Engine)
# ==========================================
class PlayerState:
    def __init__(self, level=3, clock_cards=None, waiting_room_cards=None):
        self.level = level
        self.clock = clock_cards if clock_cards is not None else []
        self.waiting_room = waiting_room_cards if waiting_room_cards is not None else []
        self.deck = []
        self.resolution_zone = []
        self.is_dead = (self.level >= 4)
        self.pending_refresh_penalty = False
        self.global_cancel_auras = [] 

    def build_deck(self, cx, lv0, lv1, lv2, lv3):
        cards = ['CX'] * cx + [0] * lv0 + [1] * lv1 + [2] * lv2 + [3] * lv3
        random.shuffle(cards)
        self.deck = cards

    def draw_from_top(self):
        if len(self.deck) == 0: self.refresh()
        return self.deck.pop()

    def refresh(self):
        self.deck = self.waiting_room.copy()
        random.shuffle(self.deck)
        self.waiting_room.clear()
        self.pending_refresh_penalty = True

    def check_level_up(self):
        while len(self.clock) >= 7:
            self.level += 1
            if self.level >= 4:
                self.is_dead = True
                break
            
            leveled_cards = self.clock[:7]
            self.clock = self.clock[7:]
            leveled_cards.sort(key=lambda x: 1 if x == 'CX' else 0)
            leveled_cards.pop(0) 
            self.waiting_room.extend(leveled_cards)

    def apply_refresh_penalty(self):
        if self.pending_refresh_penalty:
            if len(self.deck) == 0: self.refresh()
            penalty_card = self.deck.pop()
            self.clock.append(penalty_card)
            self.pending_refresh_penalty = False
            self.check_level_up()

    def deal_damage(self, amount, source="main"):
        if amount <= 0 or self.is_dead: return False

        is_canceled = False
        for _ in range(amount):
            card = self.draw_from_top()
            self.resolution_zone.append(card)
            if card == 'CX': is_canceled = True

        if is_canceled:
            self.waiting_room.extend(self.resolution_zone)
        else:
            self.clock.extend(self.resolution_zone)
            self.check_level_up()
            
        self.resolution_zone.clear()
        self.apply_refresh_penalty()

        if is_canceled:
            for aura_func, aura_args in self.global_cancel_auras:
                aura_func(self, *aura_args)
                if self.is_dead: break
                
        return is_canceled

    def discard_from_bottom(self, amount):
        discarded = []
        for _ in range(amount):
            if len(self.deck) == 0: self.refresh()
            if len(self.deck) > 0:
                card = self.deck.pop(0) 
                discarded.append(card)
        self.waiting_room.extend(discarded)
        self.apply_refresh_penalty()
        return discarded

    def look_at_top(self, amount):
        actual_amount = min(amount, len(self.deck))
        if actual_amount == 0: return []
        return self.deck[-actual_amount:][::-1]

    def put_back_to_top(self, cards):
        self.deck.extend(cards[::-1])

    # --- 新增的底层物理操作 ---
    def shuffle_back_from_wr(self, amount):
        """反洗休息室：优先把非CX洗回去，以稀释对手卡组"""
        non_cxs = [c for c in self.waiting_room if c != 'CX']
        cxs = [c for c in self.waiting_room if c == 'CX']
        to_return = []
        while len(to_return) < amount and non_cxs:
            to_return.append(non_cxs.pop())
        while len(to_return) < amount and cxs:
            to_return.append(cxs.pop())
            
        for c in to_return:
            self.waiting_room.remove(c)
        self.deck.extend(to_return)
        random.shuffle(self.deck)

    def put_from_wr_to_top(self):
        """从休息室选卡放回顶端：优先选非CX确保伤害打中"""
        non_cxs = [c for c in self.waiting_room if c != 'CX']
        if non_cxs:
            card = non_cxs.pop()
            self.waiting_room.remove(card)
            self.deck.append(card) 
        elif self.waiting_room:
            card = self.waiting_room.pop()
            self.deck.append(card)

    def put_to_clock_direct(self, amount, card_type=0):
        """强制砸血 (默认砸 0 级白板)"""
        for _ in range(amount):
            if self.is_dead: break
            self.clock.append(card_type)
            self.check_level_up()

    def add_cancel_aura(self, aura_func, *args):
        self.global_cancel_auras.append((aura_func, args))

class AttackerState:
    def __init__(self, deck_size=25, cx_count=2, soul_triggers=8):
        # 你的卡组现在能精确识别 CX、魂点和白板
        non_triggers = max(0, deck_size - cx_count - soul_triggers)
        self.deck = ['CX'] * cx_count + [1] * soul_triggers + [0] * non_triggers
        random.shuffle(self.deck)

    def trigger_soul(self):
        if len(self.deck) == 0: return 0
        card = self.deck.pop()
        return 1 if card == 1 else 0

    def reveal_and_count_souls(self, amount):
        actual_amount = min(amount, len(self.deck))
        revealed = self.deck[-actual_amount:] if actual_amount > 0 else []
        souls = sum(1 for c in revealed if c == 1)
        random.shuffle(self.deck)
        return souls
        
    def mill_and_count_cx(self, amount):
        """推自己的牌库，统计 CX 数量"""
        actual_amount = min(amount, len(self.deck))
        milled = self.deck[-actual_amount:] if actual_amount > 0 else []
        self.deck = self.deck[:-actual_amount] 
        return milled.count('CX')


# ==========================================
# 第二部分：动作积木库 (Atomic Actions)
# ==========================================
def aura_cancel_burn(defender, burn_amount):
    if not defender.is_dead:
        defender.deal_damage(burn_amount, source="aura")

def action_moca(defender, attacker, amount):
    if defender.is_dead or amount <= 0: return
    looked = defender.look_at_top(amount)
    defender.deck = defender.deck[:-len(looked)]
    put_back = [c for c in looked if c != 'CX']
    discard = [c for c in looked if c == 'CX']
    defender.waiting_room.extend(discard)
    defender.put_back_to_top(put_back)

def action_burn(defender, attacker, amount, cancel_burn=0):
    if defender.is_dead or amount <= 0: return
    if defender.deal_damage(amount) and cancel_burn > 0:
        defender.deal_damage(cancel_burn)

def action_bottom_cx_burn(defender, attacker, discard_amount, damage_per_cx):
    if defender.is_dead or discard_amount <= 0: return
    discarded_cards = defender.discard_from_bottom(discard_amount)
    cx_count = discarded_cards.count('CX')
    for _ in range(cx_count):
        defender.deal_damage(damage_per_cx)
        if defender.is_dead: break

def action_titan_burn(defender, attacker, reveal_amount, burn_times):
    if defender.is_dead: return
    soul_count = attacker.reveal_and_count_souls(reveal_amount)
    if soul_count > 0:
        for _ in range(burn_times):
            defender.deal_damage(soul_count)
            if defender.is_dead: break

def action_restand(lane, defender, attacker):
    if not defender.is_dead:
        lane.execute(defender, attacker, is_restand=True)

# --- 新增的特殊积木 ---
def action_self_mill_cx_burn(defender, attacker, mill_amount, burn_amount):
    """【积木】推自己的牌库，每有 1 张 CX 烧 X 点 (如亚丝娜/有纪)"""
    if defender.is_dead: return
    cx_count = attacker.mill_and_count_cx(mill_amount)
    for _ in range(cx_count):
        defender.deal_damage(burn_amount)
        if defender.is_dead: break

def action_chained_burn_to_clock(defender, attacker, d1, d2, clock_amt):
    """【积木】连环烧转直伤 (如佐贺源樱)"""
    if defender.is_dead: return
    if defender.deal_damage(d1) == True:
        if defender.deal_damage(d2) == True:
            for _ in range(clock_amt):
                if defender.is_dead: break
                card = defender.draw_from_top()
                defender.clock.append(card)
                defender.check_level_up()
            defender.apply_refresh_penalty()

def action_uma_top_clock(defender, attacker):
    """【积木】亮顶强制入血 (如赛马娘，选1张CX和1张非CX入血)"""
    if defender.is_dead: return
    looked = defender.look_at_top(3)
    defender.deck = defender.deck[:-len(looked)]
    
    cx_count = looked.count('CX')
    non_cx_count = len(looked) - cx_count
    
    clock_cx = min(1, cx_count)
    clock_non = min(1, non_cx_count)
    
    defender.put_to_clock_direct(clock_cx, card_type='CX')
    defender.put_to_clock_direct(clock_non, card_type=0)
    
    rest_cx = cx_count - clock_cx
    rest_non = non_cx_count - clock_non
    defender.waiting_room.extend(['CX']*rest_cx + [0]*rest_non)

def action_reshuffle_burn(defender, attacker, x_amount):
    """【积木】反洗WR烧血 (如五等分一花)"""
    if defender.is_dead: return
    actual_return = min(x_amount, len(defender.waiting_room))
    if actual_return > 0:
        defender.shuffle_back_from_wr(actual_return)
        defender.deal_damage(x_amount)

def action_wr_to_top_burn(defender, attacker, times, dmg):
    """【积木】顶WR卡并烧血 (如SAO桐人)"""
    if defender.is_dead: return
    for _ in range(times):
        if defender.is_dead: break
        defender.put_from_wr_to_top()
        defender.deal_damage(dmg)

def action_bottom_lv0_burn(defender, attacker, mill_amt, burn_amt):
    """【积木】扒底Lv0烧 (如推3张，0级和CX都算)"""
    if defender.is_dead: return
    discarded = defender.discard_from_bottom(mill_amt)
    lv0_count = sum(1 for c in discarded if c == 'CX' or c == 0)
    for _ in range(lv0_count):
        defender.deal_damage(burn_amt)
        if defender.is_dead: break

def action_shoot_to_clock(defender, attacker):
    """【积木】击倒送血 (Shoot)"""
    if defender.is_dead: return
    defender.put_to_clock_direct(1)

def action_multi_burn(defender, attacker, burn_list):
    """【积木】连环多段烧血 (如Key 1到7)"""
    if defender.is_dead: return
    for dmg in burn_list:
        defender.deal_damage(dmg)
        if defender.is_dead: break


# ==========================================
# 第三部分：事件流水线 (Attack Lane)
# ==========================================
class AttackLane:
    def __init__(self, base_soul):
        self.base_soul = base_soul
        self.on_attack_slot = []     
        self.local_cancel_slot = []  
        self.on_reverse_slot = []    
        self.encore_slot = []        
        self.replace_damage_with_segments = False 
        self.saekano_mode = False # 路人女主拦截模式

    def execute(self, defender, attacker, is_restand=False):
        if defender.is_dead: return

        # 1. 攻宣阶段
        for func, args in self.on_attack_slot:
            func(defender, attacker, *args)
            if defender.is_dead: return

        # 2. 触发与伤害阶段
        extra_soul = attacker.trigger_soul()
        total_soul = self.base_soul + extra_soul
        
        is_canceled = False
        if self.replace_damage_with_segments:
            for _ in range(total_soul):
                if defender.deal_damage(1, source="main"): is_canceled = True 
                if defender.is_dead: return
        elif self.saekano_mode:
            # 路人女主：伤害判定拦截 1级 以上
            revealed = []
            for _ in range(total_soul):
                c = defender.draw_from_top()
                revealed.append(c)
                if c == 'CX': is_canceled = True
            for c in revealed:
                if c != 'CX' and c >= 1:
                    defender.clock.append(c)
                    defender.check_level_up()
                else:
                    if is_canceled: defender.waiting_room.append(c)
                    else: 
                        defender.clock.append(c)
                        defender.check_level_up()
            defender.apply_refresh_penalty()
        else:
            is_canceled = defender.deal_damage(total_soul, source="main")

        # 3. 本路平A取消阶段
        if is_canceled:
            for func, args in self.local_cancel_slot:
                func(defender, attacker, *args)
                if defender.is_dead: return

        # 4. 击倒阶段
        for func, args in self.on_reverse_slot:
            func(defender, attacker, *args)
            if defender.is_dead: return

        # 5. 安可阶段
        if not is_restand:
            for func, args in self.encore_slot:
                func(self, defender, attacker, *args) 
                if defender.is_dead: return


# ==========================================
# 第四部分：Streamlit 可视化 UI
# ==========================================
st.set_page_config(page_title="WS 万能斩杀模拟器", page_icon="🃏", layout="wide")

st.title("🃏 Weiß Schwarz 万能斩杀模拟器")
st.markdown("基于事件驱动架构的 WS 引擎。自由拼接所有前沿机制！")

# --- 侧边栏：状态设置 ---
with st.sidebar:
    st.header("⚙️ 状态设置")
    iterations = st.selectbox("模拟次数", [10000, 50000, 100000], index=1)
    
    st.subheader("🛡️ 对手 (防守方) 状态")
    col_lvl, col_clk = st.columns(2)
    with col_lvl: def_level = st.number_input("当前等级", value=3, min_value=0, max_value=3)
    with col_clk: def_clock = st.number_input("当前时计总数", value=0, min_value=0, max_value=6)
    
    with st.expander("📝 精确录入已知公开区域 (算牌)", expanded=False):
        st.markdown("**时计区 (Clock) 具体内容**")
        clk_cx = st.number_input("Clock 中的 CX", value=0, min_value=0, max_value=def_clock)
        clk_lv3 = st.number_input("Clock 中的 3级", value=0, min_value=0)
        clk_lv2 = st.number_input("Clock 中的 2级", value=0, min_value=0)
        clk_lv1 = st.number_input("Clock 中的 1级", value=0, min_value=0)
        clk_lv0 = max(0, def_clock - clk_cx - clk_lv3 - clk_lv2 - clk_lv1)
        st.caption(f"Clock 中的 0级/白板 自动计算为: {clk_lv0} 张")
        
        st.markdown("**休息室 (Waiting Room) 具体内容**")
        wr_cx = st.number_input("WR 中的 CX", value=0, min_value=0)
        wr_lv3 = st.number_input("WR 中的 3级", value=0, min_value=0)
        wr_lv2 = st.number_input("WR 中的 2级", value=0, min_value=0)
        wr_lv1 = st.number_input("WR 中的 1级", value=0, min_value=0)
        wr_lv0 = st.number_input("WR 中的 0级/白板", value=0, min_value=0)

    st.markdown("---")
    def_deck_total = st.number_input("卡组总张数", value=30, min_value=1)
    def_cx = st.number_input("卡组剩余 CX (张)", value=8, min_value=0)
    def_lv3 = st.number_input("卡组剩余 3级 张数", value=4, min_value=0)
    def_lv2 = st.number_input("卡组剩余 2级 张数", value=2, min_value=0)
    def_lv1 = st.number_input("卡组剩余 1级 张数", value=6, min_value=0)
    def_lv0 = max(0, def_deck_total - def_cx - def_lv3 - def_lv2 - def_lv1)
    st.info(f"卡组中 0级/白板 自动计算为: {def_lv0} 张")
    
    st.subheader("⚔️ 你 (攻击方) 状态")
    att_deck_total = st.number_input("你的卡组剩余总张数", value=25, min_value=1)
    att_cx = st.number_input("你的卡组剩余 CX 张数", value=2, min_value=0)
    att_soul = st.number_input("剩余魂点 (Soul Trigger) 张数", value=8, min_value=0)

# --- 主界面：全局光环区 ---
st.header("🌐 全局光环/Buff设定")
global_cancel_auras_list = []
if st.checkbox("赋予光环：只要有伤害被取消，就额外烧血 (如 Ave Mujica 传火 / 小栗帽事件)"):
    aura_dmg = st.number_input("每次触发烧几点？", min_value=1, value=1)
    global_cancel_auras_list.append((aura_cancel_burn, [aura_dmg]))

st.divider()

# --- 辅助 UI 函数：渲染单路攻击的积木配置 ---
def render_lane_ui(lane_title, col_id):
    st.subheader(lane_title)
    base_soul = st.number_input("平A 基础魂点", min_value=0, max_value=10, value=2, key=f"soul_{col_id}")
    lane = AttackLane(base_soul)

    if st.checkbox("平A变成段数伤害 (如七大罪艾斯卡诺)", key=f"seg_{col_id}"):
        lane.replace_damage_with_segments = True
    if st.checkbox("平A附带拦截1级以上入血 (如路人女主)", key=f"saekano_{col_id}"):
        lane.saekano_mode = True

    # 1. 攻宣区
    with st.expander("⚔️ 攻宣阶段 (On-Attack)"):
        if st.checkbox("攻宣烧", key=f"cb_burn_{col_id}"):
            burn_times = st.number_input("有几次攻宣烧？", min_value=1, value=1, key=f"bt_{col_id}")
            for i in range(burn_times):
                bd = st.number_input(f"第 {i+1} 次烧几点？", min_value=0, value=1, key=f"bd_{col_id}_{i}")
                cd = st.number_input(f"第 {i+1} 次被取消时烧几点？", min_value=0, value=0, key=f"cd_{col_id}_{i}")
                lane.on_attack_slot.append((action_burn, [bd, cd]))

        if st.checkbox("摩卡控顶", key=f"cb_moca_{col_id}"):
            moca_amt = st.number_input("看顶几张？", min_value=1, value=2, key=f"moca_amt_{col_id}")
            lane.on_attack_slot.append((action_moca, [moca_amt]))

        if st.checkbox("扒底烧 (算CX)", key=f"cb_bot_{col_id}"):
            bot_amt = st.number_input("扒底几张？", min_value=1, value=3, key=f"bot_amt_{col_id}")
            bot_dmg = st.number_input("每张 CX 烧几点？", min_value=1, value=1, key=f"bot_dmg_{col_id}")
            lane.on_attack_slot.append((action_bottom_cx_burn, [bot_amt, bot_dmg]))
            
        if st.checkbox("扒底Lv0烧 (算CX和0级)", key=f"cb_bot0_{col_id}"):
            bot0_amt = st.number_input("扒底几张(Lv0)？", min_value=1, value=3, key=f"bot0_amt_{col_id}")
            bot0_dmg = st.number_input("每张 0级/CX 烧几点？", min_value=1, value=2, key=f"bot0_dmg_{col_id}")
            lane.on_attack_slot.append((action_bottom_lv0_burn, [bot0_amt, bot0_dmg]))

        if st.checkbox("亮顶算魂烧 (如铠巨)", key=f"cb_titan_{col_id}"):
            t_rev = st.number_input("亮几张？", min_value=1, value=9, key=f"t_rev_{col_id}")
            t_times = st.number_input("循环烧几次？", min_value=1, value=2, key=f"t_times_{col_id}")
            lane.on_attack_slot.append((action_titan_burn, [t_rev, t_times]))
            
        if st.checkbox("推自己牌库烧 (如SAO绝剑)", key=f"cb_self_mill_{col_id}"):
            sm_amt = st.number_input("推自己几张？", min_value=1, value=11, key=f"sm_amt_{col_id}")
            sm_dmg = st.number_input("每张 CX 烧几点？", min_value=1, value=1, key=f"sm_dmg_{col_id}")
            lane.on_attack_slot.append((action_self_mill_cx_burn, [sm_amt, sm_dmg]))
            
        if st.checkbox("连环烧转直伤 (如佐贺源樱)", key=f"cb_chain_{col_id}"):
            ch_d1 = st.number_input("首段烧几点？", min_value=1, value=1, key=f"ch_d1_{col_id}")
            ch_d2 = st.number_input("取消后再烧几点？", min_value=1, value=2, key=f"ch_d2_{col_id}")
            ch_clk = st.number_input("再取消顶几张入血？", min_value=1, value=3, key=f"ch_clk_{col_id}")
            lane.on_attack_slot.append((action_chained_burn_to_clock, [ch_d1, ch_d2, ch_clk]))
            
        if st.checkbox("亮顶强制伤害 (如赛马娘)", key=f"cb_uma_{col_id}"):
            st.info("将看顶 3 张，选 1 张 CX 和 1 张普通卡入血")
            lane.on_attack_slot.append((action_uma_top_clock, []))

    # 2. 本路取消区
    with st.expander("🛡️ 平A取消阶段 (Local Cancel)"):
        if st.checkbox("平A取消烧", key=f"cb_mc_{col_id}"):
            mc_dmg = st.number_input("平A取消烧几点？", min_value=1, value=1, key=f"mc_dmg_{col_id}")
            lane.local_cancel_slot.append((action_burn, [mc_dmg, 0]))
            
        if st.checkbox("取消时反洗WR并烧血 (如五等分一花)", key=f"cb_reshuffle_{col_id}"):
            rs_amt = st.number_input("反洗几张并烧几点？", min_value=1, value=2, key=f"rs_amt_{col_id}")
            lane.local_cancel_slot.append((action_reshuffle_burn, [rs_amt]))

    # 3. 击倒区
    with st.expander("💀 击倒阶段 (On-Reverse)"):
        if st.checkbox("击倒对手时追伤", key=f"cb_rev_{col_id}"):
            rev_dmg = st.number_input("击倒追伤几点？", min_value=1, value=1, key=f"rev_dmg_{col_id}")
            lane.on_reverse_slot.append((action_burn, [rev_dmg, 0]))
            
        if st.checkbox("击倒时顶WR卡并烧血 (如SAO桐人)", key=f"cb_wr_top_{col_id}"):
            wt_times = st.number_input("执行几次？", min_value=1, value=2, key=f"wt_times_{col_id}")
            wt_dmg = st.number_input("烧几点？", min_value=1, value=4, key=f"wt_dmg_{col_id}")
            lane.on_reverse_slot.append((action_wr_to_top_burn, [wt_times, wt_dmg]))
            
        if st.checkbox("击倒送血 (Shoot)", key=f"cb_shoot_{col_id}"):
            lane.on_reverse_slot.append((action_shoot_to_clock, []))

    # 4. 安可区
    with st.expander("🔄 安可/回合结束阶段 (Encore)"):
        if st.checkbox("攻击结束后再站 (Restand)", key=f"cb_rest_{col_id}"):
            lane.encore_slot.append((action_restand, []))
            
        if st.checkbox("后排/安可时追伤", key=f"cb_enc_burn_{col_id}"):
            enc_dmg = st.number_input("安可阶段烧几点？", min_value=1, value=1, key=f"enc_dmg_{col_id}")
            lane.encore_slot.append((lambda l, d, a, dmg: action_burn(d, a, dmg, 0), [enc_dmg]))
            
        if st.checkbox("连环多段烧血 (如Key1到7)", key=f"cb_multi_{col_id}"):
            mb_str = st.text_input("输入伤害序列 (逗号分隔)", value="1,2,3,4,5,6,7", key=f"mb_str_{col_id}")
            mb_list = [int(x.strip()) for x in mb_str.split(',') if x.strip().isdigit()]
            lane.encore_slot.append((lambda l, d, a, lst: action_multi_burn(d, a, lst), [mb_list]))

    return lane

# --- 主界面布局 ---
col1, col2, col3 = st.columns(3)
with col1: seq1 = render_lane_ui("第一路攻击 (Left)", 1)
with col2: seq2 = render_lane_ui("第二路攻击 (Center)", 2)
with col3: seq3 = render_lane_ui("第三路攻击 (Right)", 3)

# --- 运行模拟 ---
st.divider()
if st.button("🚀 开始运行斩杀模拟", use_container_width=True, type="primary"):
    if def_lv0 < 0:
        st.error("防守方卡牌数量设置有误，总张数不足！请检查左侧边栏。")
    else:
        progress_bar = st.progress(0)
        start_time = time.time()
        
        wins = 0
        wins_3_6 = 0  
        
        for i in range(iterations):
            clock_cards = ['CX']*clk_cx + [3]*clk_lv3 + [2]*clk_lv2 + [1]*clk_lv1 + [0]*clk_lv0
            wr_cards = ['CX']*wr_cx + [3]*wr_lv3 + [2]*wr_lv2 + [1]*wr_lv1 + [0]*wr_lv0
            
            defender = PlayerState(level=def_level, clock_cards=clock_cards, waiting_room_cards=wr_cards)
            defender.build_deck(def_cx, def_lv0, def_lv1, def_lv2, def_lv3)
            
            for aura_func, aura_args in global_cancel_auras_list:
                defender.add_cancel_aura(aura_func, *aura_args)
                
            attacker = AttackerState(deck_size=att_deck_total, cx_count=att_cx, soul_triggers=att_soul)
            
            seq1.execute(defender, attacker)
            seq2.execute(defender, attacker)
            seq3.execute(defender, attacker)
            
            if defender.is_dead:
                wins += 1
            elif defender.level == 3 and len(defender.clock) == 6:
                wins_3_6 += 1
                
            if i % (iterations // 20) == 0:
                progress_bar.progress(i / iterations)
                
        progress_bar.progress(1.0)
        end_time = time.time()
        
        win_rate = (wins / iterations) * 100
        rate_3_6 = (wins_3_6 / iterations) * 100
        
        st.success(f"✅ 模拟完成！耗时 {end_time - start_time:.2f} 秒")
        
        m1, m2, m3 = st.columns(3)
        m1.metric(label="模拟总次数", value=f"{iterations:,}")
        m2.metric(label="🎯 最终斩杀成功率", value=f"{win_rate:.2f}%")
        m3.metric(label="🎲 停牌于 3级6血 概率", value=f"{rate_3_6:.2f}%", help="即'卡更抽死'概率，实战中可视作变相斩杀。")