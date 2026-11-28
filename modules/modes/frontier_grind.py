from typing import Generator

from modules.context import context
from modules.items import get_item_bag, get_item_by_name
from modules.map_data import MapRSE
from modules.memory import GameState, get_game_state
from modules.modes import BattleAction
from modules.region_map import FlyDestinationRSE
from modules.player import get_player, get_player_avatar, get_player_location
from modules.pokemon import Pokemon, StatsValues, Move
from modules.pokemon_party import Party, get_party
from modules.pokemon_storage import get_pokemon_storage, PokemonStorage
from modules.pokemon_storage_navigaton import PCMainMenuNavigator, BoxNavigator
from modules.tasks import task_is_active, get_tasks, get_global_script_context
from ._interface import BotMode, BotModeError, BotModeComplete
from .ev_train import EVTrainMode, NoRotateLeadDefaultBattleStrategy
from .util import navigate_to, ensure_facing_direction
from .util.higher_level_actions import fly_to, change_lead_party_pokemon, buy_in_shop, talk_to_npc
from .util.items import teach_hm_or_tm, apply_rare_candy
from .util.pc_interaction import interact_with_pc, PCAction
from .util.sleep import wait_for_n_frames
from .util.tasks_scripts import wait_until_task_is_not_active, wait_for_task_to_start_and_finish
from ..battle_state import BattleOutcome
from ..battle_strategies import BattleStrategy
from ..encounter import EncounterInfo

LOTAD = Pokemon(b'\xBF\xFF\x37\x17\x23\x6A\xAC\x82\xC6\xC9\xCE\xBB\xBE\xFF\x00\x03\xE0\x13\x02\x02\xBC\xC9\xCE\xFF\xFF\xFF\xFF\x00\x8D\x9F\x00\x00\x9C\x84\x1F\xB4\x88\xC3\x67\x30\x9C\x95\x9B\x95\x9C\x95\x9B\x95\x9C\x95\x9B\x95\x9C\x95\x9B\x95\xAA\x94\xB6\x95\x9C\x95\x9B\x95\x93\xBD\x9B\x95\xBB\x94\x9B\x95\xFC\x95\x9B\x95\x9C\xD3\x9B\x95\x00\x00\x00\x00\x04\xFF\x12\x00\x12\x00\x08\x00\x08\x00\x08\x00\x09\x00\x08\x00')
DODUO = Pokemon(b'\x79\x1E\xF1\xF6\x23\x6A\xAC\x82\xBE\xC9\xBE\xCF\xC9\xFF\x00\x00\x00\x00\x02\x02\xBC\xC9\xCE\xFF\xFF\xFF\xFF\x00\x00\xA6\x00\x00\x5A\x74\x5D\x74\x5A\x74\x5D\x74\x5A\x74\x5D\x74\x5A\x4D\xC6\x55\x16\x9B\xE0\xEA\x5A\x74\x5D\x74\xBE\x74\x42\x74\xFB\x74\x3E\x74\x4E\x60\x57\x60\x0E\x74\x5D\x74\xB9\x38\x5D\x74\x5A\x32\x5D\x74\x00\x00\x00\x00\x1B\xFF\x3B\x00\x3B\x00\x39\x00\x24\x00\x39\x00\x17\x00\x1B\x00')
DUSKULL = Pokemon(b'\x19\xFC\x91\x14\x23\x6A\xAC\x82\xBE\xCF\xCD\xC5\xCF\xC6\xC6\xFF\x50\x45\x02\x02\xBC\xC9\xCE\xFF\xFF\xFF\xFF\x00\xB7\xCE\x00\x00\x53\x97\x3D\x96\x5A\xC2\x3D\x96\x3A\xB5\x3D\x96\xFB\x96\x0B\x97\x57\x96\xD9\x96\x12\x99\x37\x82\x3A\xD7\xA3\xB7\x47\x39\x64\x8B\x3A\x96\x3D\x96\x3A\x96\x3D\x96\x3A\x96\x3D\x96\x3A\x96\x3D\x96\x00\x00\x00\x00\x1E\xFF\x3C\x00\x3C\x00\x28\x00\x3E\x00\x16\x00\x1D\x00\x3F\x00')

LOTAD_GOAL_SET = ['Rain Dance', 'Surf', 'Giga Drain', 'Ice Beam']
DODUO_GOAL_SET = ['Drill Peck', 'Return', 'Steel Wing', 'Hyper Beam']
DUSKULL_GOAL_SET = ['Toxic', 'Will-o-wisp', 'Shadow Ball', 'Rest']


def _get_move_index_to_replace(pk: Pokemon, keep: list[str]):
    for i in range(len(pk.moves)):
        if not pk.moves[i] or pk.moves[i].move.name not in keep:
            return i
    raise BotModeError('{pk.name} does not have empty space for a new move')


class LotadBattleStrategy(NoRotateLeadDefaultBattleStrategy):

    def should_allow_evolution(self, pokemon: Pokemon, party_index: int) -> bool:
        if pokemon.level > 31:
            return True
        return False

    def which_move_should_be_replaced(self, pokemon: Pokemon, new_move: Move) -> int:
        if new_move.name not in LOTAD_GOAL_SET:
            return 4
        return _get_move_index_to_replace(pokemon, LOTAD_GOAL_SET)


def _ensure_lead_is_highest_level() -> Generator:
    highest_at = 0
    highest_level = 0
    for i in range(len(get_party())):
        if get_party()[i].level > highest_level:
            highest_at = i
            highest_level = get_party()[i].level
    if i == 0:
        return
    yield from change_lead_party_pokemon(highest_at)

class FrontierGrind(BotMode):
    @staticmethod
    def name() -> str:
        return "Frontier Grind"

    @staticmethod
    def is_selectable() -> bool:
        if get_game_state() != GameState.OVERWORLD:
            return False

        if get_player_avatar().map_group_and_number != MapRSE.BATTLE_FRONTIER_BATTLE_TOWER_LOBBY:
            return False

        if get_player_location()[1] != (22, 2):
            return False
        return True

    def __init__(self):
        self._sub_mode: BotMode = None

    def on_battle_started(self, encounter: EncounterInfo | None) -> BattleAction | BattleStrategy | None:
        if self._sub_mode is None:
            return None
        return self._sub_mode.on_battle_started(encounter)

    def on_battle_ended(self, outcome: BattleOutcome) -> None:
        if self._sub_mode is None:
            return None
        return self._sub_mode.on_battle_ended(outcome)

    def on_whiteout(self) -> bool:
        if self._sub_mode is None:
            return False
        return self._sub_mode.on_whiteout()

    def run(self) -> Generator:
        # Step 1: Getting the band back together.
        yield from setup_party()
        # Also move to a place where Fly is available, and do so after any movement so that each step ahs a predictable
        # thing to set position regardless of what steps were executed before hand.
        yield from navigate_to(MapRSE.BATTLE_FRONTIER_BATTLE_TOWER_LOBBY, (13, 9))

        def _get_party_index_of(pk: Pokemon):
            for i in range(len(get_party())):
                p = get_party()[i]
                if p.personality_value == pk.personality_value:
                    return i
            raise BotModeError('{pk.name} not in party')

        # Step 2: Train Lotad.
        goal_set = ['Rain Dance', 'Surf', 'Giga Drain', 'Ice Beam']
        lotad = get_party()[_get_party_index_of(LOTAD)]
        # TODO: knowing surf makes pathing easy.  But if Hydro Pump turns out to be better, I'll need a backup.
        if not lotad.knows_move("Surf"):
            print('teaching surf')
            yield from teach_hm_or_tm(get_item_by_name("HM03"), _get_party_index_of(LOTAD), _get_move_index_to_replace(lotad, goal_set))
        # Fastest way to get Ice Beam is by buying it from Game Corner.  There's also one in Abandoned Ship, but it's a
        # complex path (need the storage key) and involves Surf and Dive needing to be in the party.
        if not lotad.knows_move("Ice Beam"):
            ice_beam = get_item_by_name("TM13")
            if get_item_bag().quantity_of(ice_beam) == 0:
                print('fetching ice beam TM')
                yield from get_coin_case()
                yield from get_ice_beam_from_game_corner()
            idx = _get_party_index_of(LOTAD)
            lotad = get_party()[idx]  # index or reference may have changed with a party swap
            print('teaching ice beam')
            yield from teach_hm_or_tm(ice_beam, idx, _get_move_index_to_replace(lotad, goal_set))
        # Giga Drain requires having a Grass type mon in the party, which Lotad is.
        if not lotad.knows_move("Giga Drain"):
            giga_drain = get_item_by_name("TM19")
            if get_item_bag().quantity_of(giga_drain) == 0:
                print('fetching giga drain')
                yield from get_giga_drain()
            idx = _get_party_index_of(LOTAD)
            lotad = get_party()[idx]  # index or reference may have changed with a party swap
            print('teaching giga drain')
            yield from teach_hm_or_tm(giga_drain, idx, _get_move_index_to_replace(lotad, goal_set))
        # Lotad learns Rain Dance at level 31, saves getting another TM.
        # Lombre can learn Hydro Pump at level 49, otherwise we can just teach Surf.  Not decided on this one. Let's
        # program it to candy to 50 and then evolve then do the move teach so it's easier to unwind if I change my mind.

        # Move to Route 117 and put Lotad to the front.
        if get_player_avatar().map_group_and_number not in (MapRSE.MAUVILLE_CITY, MapRSE.ROUTE117):
            print('moving to training area')
            yield from fly_to(FlyDestinationRSE.MauvilleCity)
        yield from navigate_to(MapRSE.ROUTE117, (32,15))
        idx = _get_party_index_of(LOTAD)
        if idx != 0:
            yield from change_lead_party_pokemon(idx)
        # Candy Lotad to 20, so that it can reasonably deal with wilds.
        yield from apply_rare_candy(get_party()[0], 20 - get_party()[0].level, LotadBattleStrategy())

        # Setup an EvTrain mode, and yield from it.
        # TODO: Gate on EVs already being attained?
        self._sub_mode = EVTrainMode.headless_instance(StatsValues.from_dict({'hp': 4, 'speed': 252, 'special_attack': 252}), LotadBattleStrategy())

        try:
            yield from self._sub_mode.run()
        except BotModeComplete:
            # BotModeError we let through, but this says that we're done and can move onto the next thing.
            pass
        # Is there a way to setup a list of moves that it should learn?  Interested in Rain Dance (lotad 31) and maybe Hydro Pump (lombre 49).

        # Step 3: EV Train Lotad and Doduo together.

        # Step 4: Finish Doduo training.

        # Step 5: Train Duskull.

        # Step 6: Fetch all items needed and equip them.
        # Duskull -> Leftovers, maybe Chesto.  Doduo -> Silk Scarf.  Lotad -> Leftovers? Mystic Water?

        # Step 7: Return to Battle Frontier's Battle Tower.

        # Step 8: Do not loop
        raise BotModeError('Done.')


def setup_party() -> Generator:
    # We need Lotad, Doduo, and Duskull to be placed in the party, a strong mon that can handle any unforseen
    # battles, a mon with Fly, and the last can be anything.
    def _has_pk(party: Party, pid: int):
        for pk in party:
            if pk.personality_value == pid:
                return True
        return False
    
    party = get_party()
    curr_party_size = len(party)
    to_deposit = []
    to_withdraw = []
    
    highest_level = 0
    level_pk = None
    flyer = None
    for pk in party:
        if pk.level > highest_level:
            highest_level = pk.level
            level_pk = pk
        if pk.knows_move("Fly"):
            flyer = pk
    
    reserved = [LOTAD, DODUO, DUSKULL]
    if level_pk.level >= 80:
        reserved.append(level_pk)
    if flyer:
        reserved.append(flyer)
    
    # We'd like a high level mon in the party, for safety
    boxes = get_pokemon_storage()
    if highest_level < 80:
        if curr_party_size < 6:
            curr_party_size += 1
        else:
            remove = find_pk_to_remove(party, reserved, to_deposit)
            print(f'Propsing to remove {remove.name} for level mon')
            to_deposit.append(remove)
        to_withdraw.append(find_high_level_pk(boxes))
    
    # We need a pokemon with Fly for travelling
    if not flyer:
        if curr_party_size < 6:
            curr_party_size += 1
        else:
            remove = find_pk_to_remove(party, reserved, to_deposit)
            print(f'Propsing to remove {remove.name} for Fly mon')
            to_deposit.append(remove)
        to_withdraw.append(find_fly_pk(boxes))
    
    # We need to have Lotad in the party, to train to Ludicolo
    # I'm just going to assume we have a leaf stone before this.  Because setting up for a green shard grind would
    # be painful to do automatically.
    if not _has_pk(party, LOTAD.personality_value):
        if not boxes.contains_pokemon(LOTAD):
            raise BotModeError('Lotad is in netiher Party nor Storage.  Was it un-purged?')
        to_withdraw.append(LOTAD)
    
        if curr_party_size < 6:
            curr_party_size += 1
        else:
            remove = find_pk_to_remove(party, reserved, to_deposit)
            print(f'Propsing to remove {remove.name} for Lotad')
            to_deposit.append(remove)
    
    # We need to have Doduo in the party, to train to Dodrio
    if not _has_pk(party, DODUO.personality_value):
        if not boxes.contains_pokemon(DODUO):
            raise BotModeError('Doduo is in netiehr Party not Storage.  Was it un-purged?')
        to_withdraw.append(DODUO)
    
        if curr_party_size < 6:
            curr_party_size += 1
        else:
            remove = find_pk_to_remove(party, reserved, to_deposit)
            print(f'Propsing to remove {remove.name} for Doduo')
            to_deposit.append(remove)
    
    # We need to have Duskull in the party, to train to Dusclops
    if not _has_pk(party, DUSKULL.personality_value):
        if not boxes.contains_pokemon(DUSKULL):
            raise BotModeError('Duskull is in netiehr Party not Storage.  Was it un-purged?')
        to_withdraw.append(DUSKULL)
    
        if curr_party_size < 6:
            curr_party_size += 1
        else:
            remove = find_pk_to_remove(party, reserved, to_deposit)
            print(f'Propsing to remove {remove.name} for Duskull')
            to_deposit.append(remove)
    
    # TODO: path to PC, if needed? "navigate_to" "ensure_facing_direction"
    yield from interact_with_pc([PCAction.deposit_pokemon_to_box(pk) for pk in to_deposit])
    yield from interact_with_pc([PCAction.withdraw_pokemon_from_box(pk) for pk in to_withdraw])



# Returns an index in the |party| that can be removed, given a list of Pokemon which should be reserved, and
# |marked_indecies| that have already been considered for removal
def find_pk_to_remove(party: Party, reserved: list[Pokemon], already_removing: list[Pokemon]) -> int:
    keep_pids = [pk.personality_value for pk in reserved]
    keep_pids.extend([pk.personality_value for pk in already_removing])
    for pk in party:
        if pk.personality_value in keep_pids:
            continue
        return pk


def find_high_level_pk(storage: PokemonStorage):
    for box in storage.boxes:
        for slot in box.slots:
            if slot.pokemon and slot.pokemon.level >= 80:
                return slot.pokemon
    raise BotModeError("Could not find a high level pokemon in the boxes")


def find_fly_pk(storage: PokemonStorage):
    for box in storage.boxes:
        for slot in box.slots:
            if slot.pokemon and slot.pokemon.knows_move("Fly"):
                return slot.pokemon
    raise BotModeError("Could not find a pokemon with Fly in the boxes")


def get_coin_case() -> Generator:
    # Step 0: Check if we already have the coin case.
    if get_item_bag().quantity_of(get_item_by_name("Coin Case")) > 0:
        return
    print('fetching coin case')

    # First we need to get Harbor Mail.
    yield from fly_to(FlyDestinationRSE.SlateportCity)
    yield from navigate_to(MapRSE.SLATEPORT_CITY, (13, 26))
    yield from navigate_to(MapRSE.SLATEPORT_CITY_MART, (3, 3))
    yield from ensure_facing_direction("Left")
    context.emulator.press_button("A")
    yield
    yield from wait_for_task_to_start_and_finish("Task_DrawFieldMessage", "A")
    yield from wait_for_n_frames(2)
    yield from buy_in_shop([(get_item_by_name("Harbor Mail"), 1)])
    yield
    context.emulator.press_button("B")
    yield
    yield from wait_for_task_to_start_and_finish("Task_DrawFieldMessage")
    yield from wait_for_n_frames(2)
    context.emulator.press_button("B")
    yield from wait_for_n_frames(3)
    yield from navigate_to(MapRSE.SLATEPORT_CITY_MART, (3, 7))

    # Now go to Mauville to trade it for the Coin Case.
    yield from fly_to(FlyDestinationRSE.MauvilleCity)
    yield from navigate_to(MapRSE.MAUVILLE_CITY, (19,14))
    yield from talk_to_npc(1)
    while get_global_script_context().is_active:
        context.emulator.press_button("A")
        yield
    yield from wait_for_n_frames(3)
    yield from navigate_to(MapRSE.MAUVILLE_CITY_HOUSE2, (4, 8))


def get_ice_beam_from_game_corner() -> Generator:
    print('buying ice beam from game corner')
    if get_player_avatar().map_group_and_number != MapRSE.MAUVILLE_CITY:
        yield from fly_to(FlyDestinationRSE.MauvilleCity)
    # Head to the game corner to buy coins (Need 80,000P -> 4,000C)
    yield from navigate_to(MapRSE.MAUVILLE_CITY, (8, 13))
    if get_player().coins < 4000:
        yield from navigate_to(MapRSE.MAUVILLE_CITY_GAME_CORNER, (11, 4))
        yield from ensure_facing_direction("Up")
        # After each purchase, the menu is exited completely, so we do need to enter the buy menu on each loop
        while get_player().coins < 4000:
            if get_player().money < 10000:
                raise BotModeError("Not enough money to purchase more coins")
            print('purchasing coins')
            context.emulator.press_button("A")
            yield
            while get_global_script_context().native_function_name != "WaitForAorBPress":
                yield
            context.emulator.press_button("A")
            yield from wait_for_n_frames(2)
            while get_global_script_context().script_function_name == "MauvilleCity_GameCorner_EventScript_CoinsClerk":
                context.emulator.press_button("A")
                yield
            yield from wait_for_n_frames(3)
            # TODO: I would have like this to be more generic (i.e. scroll to slot 1) like the mart menu, but I don't think
            # that's necessary right now
            context.emulator.press_button("Down")
            yield
            context.emulator.press_button("A")
            yield from wait_for_n_frames(2)
            while get_global_script_context().native_function_name != "WaitForAorBPress":
                yield
            context.emulator.press_button("A")
            yield from wait_for_n_frames(2)
    yield # wait for player to become controlable
    yield from navigate_to(MapRSE.MAUVILLE_CITY_GAME_CORNER, (13, 4))
    yield from ensure_facing_direction("Up")
    # TODO: Buy Ice Beam
    context.emulator.press_button("A")
    yield
    yield from wait_for_task_to_start_and_finish("Task_DrawFieldMessage", "A")
    yield from wait_for_n_frames(2)
    context.emulator.press_button("A")
    yield
    while get_global_script_context().script_function_name != "MauvilleCity_GameCorner_EventScript_ChooseTMPrize":
        yield
    yield from wait_for_n_frames(6) # How many frames wait needed here?
    for i in range(4):
        context.emulator.press_button("Down")
        yield
        yield
    context.emulator.press_button("A")
    yield
    while get_global_script_context().script_function_name != "Std_MsgboxYesNo":
        yield
    context.emulator.press_button("A")
    yield
    while get_global_script_context().script_function_name != "MauvilleCity_GameCorner_EventScript_ChooseTMPrize":
        context.emulator.press_button("A")
        yield
    while get_global_script_context().is_active:
        context.emulator.press_button("B")
        yield
    # Wait for player to become controllable
    yield from wait_for_n_frames(3)
    yield from navigate_to(MapRSE.MAUVILLE_CITY_GAME_CORNER, (12, 10))


# Abandoned (heh) first attempt.  Need to have both Surf and Dive available, so it's not great to do immediately.
# Although might ressurect the idea if we also need the bot to farm/trade a green shard for an extra leaf stone as well.
def get_ice_beam_from_abandoned_ship() -> Generator:
    def _ensure_lead_is_highest_level(party: Party) -> Generator:
        highest_at = 0
        highest_level = 0
        for i in range(len(party)):
            if party[i].level > highest_level:
                highest_at = i
                highest_level = party[i].level
        if i == 0:
            return
        yield from change_lead_party_pokemon(highest_at)
    # Step 0: Move the highest level pokemon to the front.
    yield from _ensure_lead_is_highest_level(get_party())
    # Step 1: Fly to Dewford.
    yield from fly_to(FlyDestinationRSE.DewfordTown)
    # Step 2: Go to Abandoned Ship
    yield from navigate_to(MapRSE.ROUTE108, (29, 6))
    yield from navigate_to(MapRSE.ABANDONED_SHIP_DECK, (13, 9))
    # Ah, shit we need Dive for the Storage Key.
    yield from navigate_to(MapRSE.ABANDONED_SHIP_CORRIDORS_1F, (0,0))


def get_giga_drain() -> Generator:
    if get_player_avatar().map_group_and_number != MapRSE.LILYCOVE_CITY:
        print('flying to Lilycove')
        yield from fly_to(FlyDestinationRSE.LilycoveCity)
    # Possiblity of wild encounters / trainers.  Don't want to spoil EVs if the lead mon is one of them, and it's safer.
    yield from _ensure_lead_is_highest_level()
    # The NPC that gives it doesn't move.
    yield from navigate_to(MapRSE.ROUTE123, (108,14))
    yield from ensure_facing_direction("Up")
    context.emulator.press_button("A")
    yield
    while get_global_script_context().is_active:
        context.emulator.press_button("A")
        yield
    # Wait for player to become controllable
    yield from wait_for_n_frames(3)
