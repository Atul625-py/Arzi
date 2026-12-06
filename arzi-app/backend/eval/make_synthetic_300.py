"""Writes data/eval/synthetic_300.jsonl: 300 labelled synthetic complaints for evaluating Arzi.

Provenance: written by hand for the Arzi build team on 4 December 2026. None of these are real complaints;
names, places and events are invented or generic. The texts were written as people talk and write, not from
the keyword lists, so they test whether Arzi generalises. Labels follow the written policy:

- office: from backend/data/routing.yaml for (category, subcategory, area); None when the area is unknown and
  the office depends on it, and for emergencies or requests that belong to other channels.
- priority: P0 for emergencies; P1 for a hazard, many households, vulnerable people, or a duration at or
  beyond the category's limit; P2 otherwise; P3 for requests that belong to another channel.
- expected_lane: route, emergency, redirect, clarify (place or problem missing), review (a place Arzi cannot
  know), split (two problems in one complaint).
- cluster_id: complaints about the same problem in the same place share one; personal cases (one person's
  pension, one plot of land) never share a cluster, even in the same block.
- split: dev or test, assigned by cluster (about 70/30) with the same rule as eval.py, so rewordings of one
  problem never sit on both sides.

Run from backend/:  python -m eval.make_synthetic_300"""
from __future__ import annotations

import json
import zlib
from collections import Counter, defaultdict
from pathlib import Path

import yaml

HERE = Path(__file__).resolve().parent
DATA = HERE.parent / 'data'

# (id, cluster, lang, place, area, category, subcategory, priority, lane, text)
# lang: H Hinglish, D Hindi in Devanagari, E English.  place: gazetteer id, 'unk:<name>' for a real place
# missing from our gazetteer, or '' for none.  cluster '' means the complaint is its own cluster.
ROWS = [
    # ------------------------------------------------------------------ water supply
    (1, 'C01', 'D', 'indira_nagar', 'urban', 'water_supply', 'outage', 'P1', 'route', 'इंदिरा नगर में दो दिन से नल में पानी नहीं आया, पूरी गली परेशान है'),
    (2, 'C01', 'H', 'indira_nagar', 'urban', 'water_supply', 'outage', 'P2', 'route', 'Indira Nagar sector 14 me kal raat se supply band hai, paani ki ek boond nahi'),
    (3, 'C01', 'E', 'indira_nagar', 'urban', 'water_supply', 'outage', 'P2', 'route', 'Water has not come in Indira Nagar since yesterday morning. Please send a tanker.'),
    (4, 'C01', 'H', 'indira_nagar', 'urban', 'water_supply', 'outage', 'P1', 'route', 'indiranagar mein pani nahi aa raha 2 din se, bacche school nahi ja pa rahe naha ke'),
    (5, 'C01', 'D', 'indira_nagar', 'urban', 'water_supply', 'outage', 'P1', 'route', 'इन्दिरा नगर बी ब्लॉक में पानी की सप्लाई बंद है, कई घरों में पीने का पानी नहीं है'),
    (6, 'C02', 'H', 'aliganj', 'urban', 'water_supply', 'quality', 'P2', 'route', 'Aliganj me nal se peela aur badbudar paani aa raha hai'),
    (7, 'C02', 'D', 'aliganj', 'urban', 'water_supply', 'quality', 'P1', 'route', 'अलीगंज में गंदा पानी आ रहा है, पीने लायक नहीं है, बच्चे बीमार हो रहे हैं'),
    (8, 'C02', 'E', 'aliganj', 'urban', 'water_supply', 'quality', 'P1', 'route', 'Muddy, smelly water coming from the taps in Aliganj for three days'),
    (9, 'C02', 'H', 'aliganj', 'urban', 'water_supply', 'quality', 'P2', 'route', 'aliganj sector C mein paani mein keede aur mitti aa rahi hai'),
    (10, 'C03', 'H', 'mahanagar', 'urban', 'water_supply', 'low_pressure', 'P2', 'route', 'Mahanagar mein paani ka pressure bahut kam hai, upar ki manzil tak nahi chadhta'),
    (11, 'C03', 'D', 'mahanagar', 'urban', 'water_supply', 'low_pressure', 'P2', 'route', 'महानगर में पानी बहुत धीमा आता है, टंकी भर ही नहीं पाती'),
    (12, 'C03', 'E', 'mahanagar', 'urban', 'water_supply', 'low_pressure', 'P2', 'route', 'Very low water pressure in Mahanagar, only a trickle comes in the morning'),
    (13, 'C04', 'E', 'hazratganj', 'urban', 'water_supply', 'leakage', 'P2', 'route', 'A water pipeline has burst near the Hazratganj crossing, water is flowing on the road'),
    (14, 'C04', 'H', 'hazratganj', 'urban', 'water_supply', 'leakage', 'P2', 'route', 'Hazratganj chauraha ke paas pipe phat gaya hai, sadak par paani beh raha hai'),
    (15, 'C04', 'D', 'hazratganj', 'urban', 'water_supply', 'leakage', 'P2', 'route', 'हज़रतगंज में पाइपलाइन लीक है, सुबह से पानी बर्बाद हो रहा है'),
    (16, 'C05', 'D', 'demo_rasulpur', 'rural', 'water_supply', 'handpump', 'P1', 'route', 'ग्राम रसूलपुर में सरकारी हैंडपंप एक महीने से खराब है'),
    (17, 'C05', 'H', 'demo_rasulpur', 'rural', 'water_supply', 'handpump', 'P2', 'route', 'Rasulpur gaon ka handpump kharab pada hai, aurton ko door se paani lana padta hai'),
    (18, 'C05', 'E', 'demo_rasulpur', 'rural', 'water_supply', 'handpump', 'P1', 'route', 'The hand pump in Rasulpur village is broken, the whole village depends on it'),
    (19, '', 'H', 'vikas_nagar', 'urban', 'water_supply', 'outage', 'P1', 'route', 'Vikas Nagar mein teen din se paani nahi aaya, buzurg maa-baap pareshan hain'),
    (20, '', 'D', 'aashiana', 'urban', 'water_supply', 'outage', 'P2', 'route', 'आशियाना में पानी की सप्लाई सुबह से बंद है'),
    (21, '', 'E', 'telibagh', 'urban', 'water_supply', 'outage', 'P2', 'route', 'No water in Telibagh since last night'),
    (22, '', 'H', 'rajajipuram', 'urban', 'water_supply', 'low_pressure', 'P2', 'route', 'Rajajipuram mein paani ka pressure itna kam ki motor bhi nahi khichti'),
    (23, '', 'D', 'kaiserbagh', 'urban', 'water_supply', 'quality', 'P2', 'route', 'कैसरबाग में नल से काला पानी आ रहा है'),
    (24, '', 'E', 'nishatganj', 'urban', 'water_supply', 'quality', 'P1', 'route', 'Contaminated water in Nishatganj, several families have stomach problems'),
    (25, '', 'H', 'alambagh', 'urban', 'water_supply', 'leakage', 'P2', 'route', 'Alambagh me paani ki line leak ho rahi hai, ghar ke saamne keechad ho gaya'),
    (26, '', 'D', 'vrindavan_yojana', 'urban', 'water_supply', 'leakage', 'P2', 'route', 'वृंदावन योजना सेक्टर 6 में पानी की पाइप टूटी है, पानी बह रहा है'),
    (27, '', 'H', 'demo_ramnagar', 'rural', 'water_supply', 'outage', 'P1', 'route', 'Malihabad ke Ramnagar gaon mein nal jal yojana ka paani 10 din se nahi aaya'),
    (28, '', 'D', 'demo_haripur', 'rural', 'water_supply', 'outage', 'P1', 'route', 'हरिपुर गाँव में पानी की टंकी से सप्लाई एक हफ़्ते से बंद है'),
    (29, '', 'E', 'blk_bkt', 'rural', 'water_supply', 'quality', 'P2', 'route', 'Bakshi Ka Talab: the village tap water is dirty and yellow'),
    (30, '', 'H', 'blk_kakori', 'rural', 'water_supply', 'handpump', 'P2', 'route', 'Kakori mein naya handpump lagwana hai, purana toot gaya'),
    (31, '', 'D', 'blk_gosainganj', 'rural', 'water_supply', 'low_pressure', 'P2', 'route', 'गोसाईंगंज ब्लॉक के गाँव में पानी का दबाव बहुत कम है'),
    (32, '', 'E', 'vibhuti_khand', 'urban', 'water_supply', 'outage', 'P2', 'route', 'Water supply is cut in Vibhuti Khand since Sunday'),
    (33, '', 'H', 'charbagh', 'urban', 'water_supply', 'outage', 'P1', 'route', 'Charbagh station ke peeche wali gali mein paani nahi aa raha 4 din se, pura mohalla pareshan'),
    (34, '', 'D', 'aminabad', 'urban', 'water_supply', 'leakage', 'P2', 'route', 'अमीनाबाद में पानी के पाइप से रिसाव हो रहा है'),
    (35, '', 'H', 'unk:Thakurganj', 'urban', 'water_supply', 'outage', 'P1', 'review', 'Thakurganj mein do din se paani nahi'),
    (36, '', 'D', 'unk:Daliganj', 'urban', 'water_supply', 'quality', 'P2', 'review', 'डालीगंज में गंदा पानी आ रहा है'),
    (37, '', 'H', '', '', 'water_supply', 'outage', 'P2', 'clarify', 'Paani nahi aa raha subah se, kya karein'),

    # ------------------------------------------------------------------ electricity
    (38, 'C06', 'H', 'jankipuram', 'urban', 'electricity', 'outage', 'P1', 'route', 'Jankipuram mein kal raat se bijli gayab hai'),
    (39, 'C06', 'D', 'jankipuram', 'urban', 'electricity', 'outage', 'P2', 'route', 'जानकीपुरम विस्तार में 12 घंटे से लाइट नहीं है'),
    (40, 'C06', 'E', 'jankipuram', 'urban', 'electricity', 'outage', 'P1', 'route', 'Power cut in Jankipuram since yesterday evening, no update from the substation'),
    (41, 'C06', 'H', 'jankipuram', 'urban', 'electricity', 'outage', 'P1', 'route', 'jankipuram sector 4 me light nahi hai poore din se, garmi me bachche bimaar'),
    (42, 'C06', 'D', 'jankipuram', 'urban', 'electricity', 'outage', 'P1', 'route', 'जानकीपुरम में बिजली कटौती से पूरा इलाका अंधेरे में है'),
    (43, 'C07', 'H', 'chinhat', 'urban', 'electricity', 'transformer', 'P1', 'route', 'Chinhat mein transformer jal gaya hai, do din se bijli nahi'),
    (44, 'C07', 'D', 'chinhat', 'urban', 'electricity', 'transformer', 'P1', 'route', 'चिनहट में ट्रांसफार्मर फुंक गया है, कई मोहल्लों में बिजली नहीं'),
    (45, 'C07', 'E', 'chinhat', 'urban', 'electricity', 'transformer', 'P2', 'route', 'The transformer near Chinhat market is burnt and there is no power'),
    (46, 'C07', 'H', 'chinhat', 'urban', 'electricity', 'transformer', 'P2', 'route', 'chinhat ka transformer kharab, MVVNL wale aa hi nahi rahe'),
    (47, 'C08', 'H', 'kapoorthala', 'urban', 'electricity', 'voltage', 'P2', 'route', 'Kapoorthala mein voltage itna kam hai ki fridge nahi chalta'),
    (48, 'C08', 'D', 'kapoorthala', 'urban', 'electricity', 'voltage', 'P2', 'route', 'कपूरथला में बिजली का वोल्टेज बहुत कम आता है, पंखा भी धीमा चलता है'),
    (49, 'C08', 'E', 'kapoorthala', 'urban', 'electricity', 'voltage', 'P2', 'route', 'Low voltage in Kapoorthala every evening, appliances are getting damaged'),
    (50, 'C09', 'H', 'aminabad', 'urban', 'electricity', 'hazard', 'P0', 'emergency', 'Aminabad mein bijli ka taar toot kar sadak par pada hai'),
    (51, 'C09', 'D', 'aminabad', 'urban', 'electricity', 'hazard', 'P0', 'emergency', 'अमीनाबाद बाज़ार में खंभे से तार टूटकर नीचे लटक रहा है, करंट है'),
    (52, 'C09', 'E', 'aminabad', 'urban', 'electricity', 'hazard', 'P0', 'emergency', 'Live electric wire hanging low in Aminabad market, people could get a shock'),
    (53, '', 'H', 'telibagh', 'urban', 'electricity', 'billing', 'P2', 'route', 'Telibagh mein bijli ka bill galat aaya hai, 15 hazaar ka'),
    (54, '', 'D', 'rajajipuram', 'urban', 'electricity', 'billing', 'P2', 'route', 'राजाजीपुरम में मीटर तेज़ चल रहा है, बिल दोगुना आया'),
    (55, '', 'E', 'aashiana', 'urban', 'electricity', 'billing', 'P2', 'route', 'My electricity bill in Aashiana is three times the normal amount'),
    (56, 'C25', 'H', 'blk_malihabad', 'rural', 'electricity', 'outage', 'P1', 'route', 'Malihabad ke gaon mein 3 din se light nahi'),
    (57, '', 'D', 'blk_mohanlalganj', 'rural', 'electricity', 'outage', 'P2', 'route', 'मोहनलालगंज क्षेत्र में दिन में सिर्फ़ चार घंटे बिजली आती है'),
    (58, '', 'E', 'vikas_nagar', 'urban', 'electricity', 'outage', 'P2', 'route', 'Frequent power cuts in Vikas Nagar, ten times a day'),
    (59, '', 'H', 'indira_nagar', 'urban', 'electricity', 'transformer', 'P2', 'route', 'Indira Nagar mein transformer se tel beh raha hai aur awaaz aa rahi hai'),
    (60, '', 'D', 'alambagh', 'urban', 'electricity', 'hazard', 'P1', 'route', 'आलमबाग में बिजली का खंभा झुक गया है, कभी भी गिर सकता है'),
    (61, '', 'H', 'hazratganj', 'urban', 'electricity', 'hazard', 'P0', 'emergency', 'Hazratganj me ek ghar me current aa raha hai deewar me, chhoone se jhatka lagta hai'),
    (62, '', 'E', 'nishatganj', 'urban', 'electricity', 'outage', 'P1', 'route', 'Electricity has been out in Nishatganj for 2 days and my elderly father needs his oxygen machine'),
    (63, '', 'D', 'blk_bkt', 'rural', 'electricity', 'transformer', 'P1', 'route', 'बीकेटी के गाँव में ट्रांसफार्मर दो हफ़्ते से खराब है'),
    (64, '', 'H', 'vrindavan_yojana', 'urban', 'electricity', 'voltage', 'P2', 'route', 'Vrindavan Yojana mein voltage fluctuation se TV jal gaya'),
    (65, '', 'E', '', '', 'electricity', 'outage', 'P2', 'clarify', 'There is no electricity in our area'),
    (66, '', 'H', 'mahanagar', 'urban', 'electricity', 'billing', 'P2', 'route', 'Bijli ka meter kharab hai, reading nahi dikhati, Mahanagar'),
    (67, '', 'D', 'vibhuti_khand', 'urban', 'electricity', 'outage', 'P2', 'route', 'विभूति खंड में रात भर बिजली नहीं रही, कोई सुनवाई नहीं'),
    (68, '', 'H', 'demo_haripur', 'rural', 'electricity', 'hazard', 'P0', 'emergency', 'Gosainganj ke Haripur gaon me bijli ka taar neeche jhool raha hai, bachche khelte hain wahan'),
    (69, '', 'E', 'kaiserbagh', 'urban', 'electricity', 'hazard', 'P0', 'emergency', 'Street pole wire sparking near Kaiserbagh bus stand'),

    # ------------------------------------------------------------------ street lighting
    (70, 'C10', 'H', 'vipul_khand', 'urban', 'street_lighting', 'not_working', 'P1', 'route', 'Vipul Khand mein street light ek hafte se band hai, raat ko andhera'),
    (71, 'C10', 'D', 'vipul_khand', 'urban', 'street_lighting', 'not_working', 'P2', 'route', 'विपुल खंड की गली की सारी लाइटें खराब हैं, औरतों को रात में डर लगता है'),
    (72, 'C10', 'E', 'vipul_khand', 'urban', 'street_lighting', 'not_working', 'P2', 'route', 'All street lights on the Vipul Khand main road are off'),
    (73, 'C10', 'H', 'vipul_khand', 'urban', 'street_lighting', 'not_working', 'P2', 'route', 'vipul khand me light ke khambe ki batti nahi jalti'),
    (74, 'C11', 'D', 'aashiana', 'urban', 'street_lighting', 'pole_damaged', 'P1', 'route', 'आशियाना में स्ट्रीट लाइट का खंभा टूटकर टेढ़ा हो गया है'),
    (75, 'C11', 'E', 'aashiana', 'urban', 'street_lighting', 'pole_damaged', 'P1', 'route', 'A street light pole in Aashiana is broken and leaning over the road'),
    (76, '', 'H', 'aliganj', 'urban', 'street_lighting', 'not_working', 'P2', 'route', 'Aliganj sector H mein street light din mein bhi jalti rehti hai'),
    (77, '', 'D', 'nishatganj', 'urban', 'street_lighting', 'not_working', 'P1', 'route', 'निशातगंज पुल के पास की स्ट्रीट लाइट तीन महीने से बंद है'),
    (78, '', 'E', 'rajajipuram', 'urban', 'street_lighting', 'not_working', 'P2', 'route', 'Street lights not working in Rajajipuram sector 12'),
    (79, '', 'H', 'demo_rasulpur', 'rural', 'street_lighting', 'not_working', 'P2', 'route', 'Mohanlalganj ke Rasulpur gaon mein solar light kharab hai'),
    (80, 'C34', 'D', 'demo_ramnagar', 'rural', 'street_lighting', 'not_working', 'P1', 'route', 'मलिहाबाद के रामनगर गाँव में गली की बत्ती महीनों से खराब है'),
    (81, '', 'E', 'telibagh', 'urban', 'street_lighting', 'not_working', 'P2', 'route', 'Dark stretch near Telibagh crossing, no street light, chain snatching happens'),
    (82, 'C39', 'H', 'kaiserbagh', 'urban', 'street_lighting', 'pole_damaged', 'P1', 'route', 'Kaiserbagh mein khamba gira pada hai street light ka'),
    (83, '', 'D', 'chinhat', 'urban', 'street_lighting', 'not_working', 'P2', 'route', 'चिनहट में नई स्ट्रीट लाइट लगवानी है, पूरी सड़क अंधेरी है'),

    # ------------------------------------------------------------------ garbage and cleaning
    (84, 'C12', 'H', 'rajajipuram', 'urban', 'sanitation', 'not_lifted', 'P1', 'route', 'Rajajipuram mein kooda gaadi chaar din se nahi aayi'),
    (85, 'C12', 'D', 'rajajipuram', 'urban', 'sanitation', 'not_lifted', 'P2', 'route', 'राजाजीपुरम में कूड़ा नहीं उठ रहा, बदबू से परेशान हैं'),
    (86, 'C12', 'E', 'rajajipuram', 'urban', 'sanitation', 'not_lifted', 'P1', 'route', 'Garbage has not been collected in Rajajipuram for a week'),
    (87, 'C12', 'H', 'rajajipuram', 'urban', 'sanitation', 'not_lifted', 'P2', 'route', 'rajajipuram sector 9 ke corner par kooda ka dher lag gaya hai'),
    (88, 'C13', 'D', 'alambagh', 'urban', 'sanitation', 'dead_animal', 'P2', 'route', 'आलमबाग में सड़क किनारे मरा हुआ कुत्ता पड़ा है, दो दिन से'),
    (89, 'C13', 'H', 'alambagh', 'urban', 'sanitation', 'dead_animal', 'P2', 'route', 'Alambagh mein mari hui gaay padi hai sadak par, koi uthane nahi aaya'),
    (90, 'C14', 'E', 'hazratganj', 'urban', 'sanitation', 'street_cleaning', 'P2', 'route', 'Hazratganj market lanes have not been swept for days'),
    (91, 'C14', 'H', 'hazratganj', 'urban', 'sanitation', 'street_cleaning', 'P2', 'route', 'Hazratganj ki galiyon mein jhaadu nahi lagti, gandagi faili hai'),
    (92, 'C23', 'D', 'vikas_nagar', 'urban', 'sanitation', 'not_lifted', 'P2', 'route', 'विकास नगर में कूड़ेदान भरकर सड़क पर कूड़ा फैल रहा है'),
    (93, '', 'E', 'mahanagar', 'urban', 'sanitation', 'not_lifted', 'P1', 'route', 'Overflowing garbage bin in Mahanagar near the school, children pass every day'),
    (94, '', 'H', 'kapoorthala', 'urban', 'sanitation', 'street_cleaning', 'P2', 'route', 'Kapoorthala market mein safai karmchari aate hi nahi'),
    (95, '', 'D', 'nishatganj', 'urban', 'sanitation', 'dead_animal', 'P2', 'route', 'निशातगंज में मरी हुई बिल्ली पड़ी है'),
    (96, '', 'H', 'blk_bkt', 'rural', 'sanitation', 'not_lifted', 'P2', 'route', 'Bakshi ka Talab ke gaon mein kooda jalaya ja raha hai, dhuan bhar gaya'),
    (97, 'C35', 'E', 'demo_haripur', 'rural', 'sanitation', 'not_lifted', 'P2', 'route', 'Haripur village has no garbage collection at all, waste is dumped near the pond'),
    (98, '', 'D', 'jankipuram', 'urban', 'sanitation', 'not_lifted', 'P2', 'route', 'जानकीपुरम में नाले के पास कूड़े का ढेर लगा है'),
    (99, '', 'H', 'aminabad', 'urban', 'sanitation', 'not_lifted', 'P2', 'route', 'Aminabad mein sabzi mandi ka kachra roz sadak par chhod diya jata hai'),
    (100, '', 'E', 'vrindavan_yojana', 'urban', 'sanitation', 'street_cleaning', 'P2', 'route', 'Please send sweepers to Vrindavan Yojana sector 9, roads are filthy'),
    (101, '', 'D', 'telibagh', 'urban', 'sanitation', 'dead_animal', 'P2', 'route', 'तेलीबाग में मरा हुआ सूअर सड़क पर है, बहुत बदबू'),
    (102, '', 'H', '', '', 'sanitation', 'not_lifted', 'P2', 'clarify', 'Kooda gaadi nahi aati hamare mohalle mein'),

    # ------------------------------------------------------------------ drains and sewer
    (103, 'C15', 'H', 'charbagh', 'urban', 'drainage_sewer', 'sewer_overflow', 'P2', 'route', 'Charbagh mein sewer ka paani sadak par beh raha hai'),
    (104, 'C15', 'D', 'charbagh', 'urban', 'drainage_sewer', 'sewer_overflow', 'P1', 'route', 'चारबाग में सीवर उफन रहा है, गंदा पानी कई घरों में घुस रहा है'),
    (105, 'C15', 'E', 'charbagh', 'urban', 'drainage_sewer', 'sewer_overflow', 'P1', 'route', 'Sewage overflowing on the Charbagh road for three days'),
    (106, 'C15', 'H', 'charbagh', 'urban', 'drainage_sewer', 'sewer_overflow', 'P2', 'route', 'charbagh ke paas gutter choke hai aur paani bahar aa raha hai'),
    (107, 'C16', 'D', 'kaiserbagh', 'urban', 'drainage_sewer', 'open_manhole', 'P1', 'route', 'कैसरबाग में सीवर का मैनहोल खुला पड़ा है, कोई भी गिर सकता है'),
    (108, 'C16', 'H', 'kaiserbagh', 'urban', 'drainage_sewer', 'open_manhole', 'P1', 'route', 'Kaiserbagh mein khula manhole hai, dhakkan chori ho gaya'),
    (109, 'C16', 'E', 'kaiserbagh', 'urban', 'drainage_sewer', 'open_manhole', 'P1', 'route', 'Open manhole on the main road in Kaiserbagh, very dangerous at night'),
    (110, 'C17', 'H', 'telibagh', 'urban', 'drainage_sewer', 'waterlogging', 'P2', 'route', 'Telibagh mein baarish ke baad paani bhar gaya hai, nikal nahi raha'),
    (111, 'C17', 'D', 'telibagh', 'urban', 'drainage_sewer', 'waterlogging', 'P2', 'route', 'तेलीबाग में जलभराव है, सड़क पर घुटनों तक पानी'),
    (112, 'C17', 'E', 'telibagh', 'urban', 'drainage_sewer', 'waterlogging', 'P1', 'route', 'Severe waterlogging in Telibagh after the rain, many houses flooded'),
    (113, '', 'D', 'aliganj', 'urban', 'drainage_sewer', 'drain_blocked', 'P2', 'route', 'अलीगंज में नाली जाम है, पानी गली में फैल रहा है'),
    (114, '', 'H', 'indira_nagar', 'urban', 'drainage_sewer', 'drain_blocked', 'P1', 'route', 'Indira Nagar mein naali saaf nahi hui mahino se'),
    (115, '', 'E', 'vikas_nagar', 'urban', 'drainage_sewer', 'drain_blocked', 'P2', 'route', 'Blocked drain in Vikas Nagar sector 2, mosquito breeding'),
    (116, '', 'D', 'demo_haripur', 'rural', 'drainage_sewer', 'drain_blocked', 'P2', 'route', 'गोसाईंगंज के हरिपुर गाँव में नाली टूटी है, गंदा पानी रास्ते पर'),
    (117, '', 'H', 'blk_malihabad', 'rural', 'drainage_sewer', 'waterlogging', 'P2', 'route', 'Malihabad ke gaon mein naali nahi bani, paani ghar ke saamne rukta hai'),
    (118, '', 'E', 'mahanagar', 'urban', 'drainage_sewer', 'sewer_overflow', 'P2', 'route', 'Sewer line choked in Mahanagar, foul smell in the whole lane'),
    (119, '', 'D', 'rajajipuram', 'urban', 'drainage_sewer', 'drain_blocked', 'P2', 'route', 'राजाजीपुरम में नाले की सफ़ाई नहीं हुई, बारिश में पानी भर जाता है'),
    (120, '', 'H', 'nishatganj', 'urban', 'drainage_sewer', 'open_manhole', 'P1', 'route', 'Nishatganj mein manhole ka dhakkan toota hua hai'),
    (121, '', 'E', 'kapoorthala', 'urban', 'drainage_sewer', 'drain_blocked', 'P2', 'route', 'Drain near Kapoorthala crossing is overflowing onto the road'),
    (122, '', 'H', 'blk_bkt', 'rural', 'drainage_sewer', 'drain_blocked', 'P2', 'route', 'BKT ke gaon me naali jaam, paani sadak par'),

    # ------------------------------------------------------------------ roads
    (123, 'C18', 'H', 'alambagh', 'urban', 'roads', 'potholes', 'P2', 'route', 'Alambagh mein sadak par bade bade gaddhe hain'),
    (124, 'C18', 'D', 'alambagh', 'urban', 'roads', 'potholes', 'P1', 'route', 'आलमबाग की मुख्य सड़क में गड्ढे हैं, रोज़ दुर्घटना होती है'),
    (125, 'C18', 'E', 'alambagh', 'urban', 'roads', 'potholes', 'P1', 'route', 'Huge potholes on the Alambagh main road, two-wheelers keep falling'),
    (126, 'C18', 'H', 'alambagh', 'urban', 'roads', 'potholes', 'P2', 'route', 'alambagh chauraha ke paas road mein gaddhe'),
    (127, 'C19', 'D', 'vikas_nagar', 'urban', 'roads', 'damaged', 'P2', 'route', 'विकास नगर में सड़क पूरी तरह टूट चुकी है, बजरी बिखरी है'),
    (128, 'C19', 'E', 'vikas_nagar', 'urban', 'roads', 'damaged', 'P2', 'route', 'The road in Vikas Nagar sector 6 is completely broken'),
    (129, '', 'H', 'jankipuram', 'urban', 'roads', 'damaged', 'P1', 'route', 'Jankipuram mein nayi sadak ek mahine mein ukhad gayi'),
    (130, '', 'D', 'demo_ramnagar', 'rural', 'roads', 'damaged', 'P2', 'route', 'मलिहाबाद से रामनगर गाँव की सड़क टूटी है, बारिश में चलना मुश्किल'),
    (131, '', 'E', 'demo_haripur', 'rural', 'roads', 'potholes', 'P2', 'route', 'The village road to Haripur is full of potholes, the ambulance cannot come'),
    (132, '', 'H', 'blk_kakori', 'rural', 'roads', 'damaged', 'P1', 'route', 'Kakori ke paas pul ki sadak dhans gayi hai, accident ka khatra hai'),
    (133, 'C37', 'D', 'mahanagar', 'urban', 'roads', 'potholes', 'P2', 'route', 'महानगर में सड़क पर गड्ढों में पानी भरा है'),
    (134, '', 'E', 'telibagh', 'urban', 'roads', 'damaged', 'P2', 'route', 'Speed breaker broken on the Telibagh road'),
    (135, '', 'H', 'vibhuti_khand', 'urban', 'roads', 'damaged', 'P2', 'route', 'Gomti Nagar Vibhuti Khand mein road digging ke baad theek nahi kiya'),
    (136, '', 'D', 'blk_chinhat', 'rural', 'roads', 'potholes', 'P2', 'route', 'चिनहट ब्लॉक के गाँव की सड़क पर गड्ढे हैं'),
    (137, '', 'E', 'aminabad', 'urban', 'roads', 'damaged', 'P1', 'route', 'Road near Aminabad is broken for 3 weeks'),
    (138, '', 'H', '', '', 'roads', 'potholes', 'P1', 'clarify', 'Sadak par gaddhe hain, roz accident hote hain'),

    # ------------------------------------------------------------------ ration
    (139, 'C20', 'D', 'demo_rasulpur', 'rural', 'ration_pds', 'not_received', 'P1', 'route', 'रसूलपुर गाँव में कोटेदार दो महीने से राशन नहीं दे रहा'),
    (140, 'C20', 'H', 'demo_rasulpur', 'rural', 'ration_pds', 'not_received', 'P2', 'route', 'Rasulpur ke kotedar ne is mahine ka gehun nahi diya'),
    (141, 'C20', 'E', 'demo_rasulpur', 'rural', 'ration_pds', 'not_received', 'P2', 'route', 'Ration shop in Rasulpur village has not distributed grain this month'),
    (142, '', 'H', 'aliganj', 'urban', 'ration_pds', 'card', 'P1', 'route', 'Mera ration card ban nahi raha, 6 mahine se chakkar laga raha hoon, Aliganj'),
    (143, '', 'D', 'jankipuram', 'urban', 'ration_pds', 'overcharging', 'P2', 'route', 'राशन की दुकान पर तौल में कम अनाज दिया जाता है, जानकीपुरम'),
    (144, '', 'E', 'chinhat', 'urban', 'ration_pds', 'overcharging', 'P2', 'route', 'The ration dealer in Chinhat charges extra money for each kilo'),
    (145, '', 'H', 'indira_nagar', 'urban', 'ration_pds', 'card', 'P2', 'route', 'Ration card mein naam jodna hai bachche ka, Indira Nagar'),
    (146, '', 'D', 'blk_malihabad', 'rural', 'ration_pds', 'not_received', 'P2', 'route', 'अंत्योदय कार्ड होने के बाद भी राशन नहीं मिला, मलिहाबाद'),
    (147, '', 'E', 'telibagh', 'urban', 'ration_pds', 'card', 'P2', 'route', 'My name was removed from the ration card without reason, Telibagh'),
    (148, 'C33', 'H', 'blk_kakori', 'rural', 'ration_pds', 'not_received', 'P2', 'route', 'Kotedar dukaan band rakhta hai, Kakori'),
    (149, '', 'D', '', '', None, None, 'P3', 'redirect', 'राशन कार्ड बनवाने के लिए रिश्वत मांगी जा रही है'),
    (150, '', 'H', 'alambagh', 'urban', 'ration_pds', 'not_received', 'P2', 'route', 'Free ration ka gehun kharab aur keede wala diya gaya, Alambagh'),

    # ------------------------------------------------------------------ pensions and welfare (personal cases)
    (151, '', 'D', 'aliganj', 'urban', 'pensions_welfare', 'old_age', 'P1', 'route', 'मेरी वृद्धावस्था पेंशन चार महीने से नहीं आई, उम्र 72 साल, अलीगंज'),
    (152, '', 'H', 'jankipuram', 'urban', 'pensions_welfare', 'widow', 'P1', 'route', 'Vidhwa pension ka paisa 3 mahine se khate mein nahi aaya, Jankipuram'),
    (153, '', 'E', 'aashiana', 'urban', 'pensions_welfare', 'disability', 'P1', 'route', 'My disability pension has stopped since January, Aashiana'),
    (154, '', 'H', 'mahanagar', 'urban', 'pensions_welfare', 'scholarship', 'P2', 'route', 'Beti ki scholarship ka paisa nahi aaya, college fees bharni hai, Mahanagar'),
    (155, '', 'D', 'blk_mohanlalganj', 'rural', 'pensions_welfare', 'disability', 'P1', 'route', 'विकलांग प्रमाण पत्र बनने के बाद भी पेंशन शुरू नहीं हुई, मोहनलालगंज'),
    (156, '', 'H', 'blk_malihabad', 'rural', 'pensions_welfare', 'old_age', 'P1', 'route', 'Budhape ki pension ka form jama kiya tha 6 mahine pehle, ab tak kuch nahi, Malihabad'),
    (157, '', 'E', 'blk_kakori', 'rural', 'pensions_welfare', 'widow', 'P1', 'route', 'Widow pension application pending for a year in Kakori block'),
    (158, '', 'D', 'kapoorthala', 'urban', 'pensions_welfare', 'scholarship', 'P2', 'route', 'छात्रवृत्ति का आवेदन रिजेक्ट हो गया, कारण नहीं बताया, कपूरथला'),
    (159, '', 'H', '', '', 'pensions_welfare', None, 'P2', 'clarify', 'Pension aani band ho gayi hai'),
    (160, '', 'E', 'charbagh', 'urban', 'pensions_welfare', 'old_age', 'P1', 'route', 'Old age pension of my mother (80) not credited for 5 months, Charbagh'),
    (161, '', 'D', 'nishatganj', 'urban', 'pensions_welfare', 'disability', 'P1', 'route', 'दिव्यांग बेटे की पेंशन रुकी है, निशातगंज'),
    (162, '', 'H', 'telibagh', 'urban', 'pensions_welfare', 'scholarship', 'P2', 'route', 'Scholarship portal par form submit nahi ho raha, Telibagh'),
    (163, '', 'E', 'rajajipuram', 'urban', 'pensions_welfare', 'widow', 'P2', 'route', "Family pension after my husband's death has not started, Rajajipuram"),
    (164, '', 'D', 'vikas_nagar', 'urban', 'pensions_welfare', None, 'P2', 'route', 'पेंशन का पैसा गलत खाते में चला गया, विकास नगर'),
    (165, 'C40', 'H', 'blk_gosainganj', 'rural', 'pensions_welfare', 'disability', 'P1', 'route', 'Viklang pension ke liye camp kab lagega, Gosainganj'),

    # ------------------------------------------------------------------ land records and certificates (personal cases)
    (166, '', 'D', 'blk_malihabad', 'rural', 'land_revenue', 'records_error', 'P2', 'route', 'खतौनी में मेरा नाम गलत लिखा है, सुधार नहीं हो रहा, मलिहाबाद'),
    (167, '', 'H', 'blk_mohanlalganj', 'rural', 'land_revenue', 'mutation', 'P1', 'route', 'Daakhil kharij 8 mahine se pending hai, Mohanlalganj'),
    (168, '', 'E', 'blk_sarojini_nagar', 'rural', 'land_revenue', 'certificate', 'P2', 'route', 'Income certificate application pending for 20 days in Sarojini Nagar tehsil'),
    (169, '', 'H', 'blk_kakori', 'rural', 'land_revenue', 'measurement', 'P2', 'route', 'Zameen ki paimaish nahi ho rahi, lekhpal aata nahi, Kakori'),
    (170, '', 'D', 'lko_city', 'urban', 'land_revenue', 'certificate', 'P1', 'clarify', 'जाति प्रमाण पत्र के लिए एक महीने से चक्कर लगा रहे हैं, लखनऊ'),
    (171, '', 'E', 'blk_bkt', 'rural', 'land_revenue', 'measurement', 'P2', 'route', 'Boundary measurement needed for my plot in Bakshi Ka Talab'),
    (172, '', 'H', 'chinhat', 'urban', 'land_revenue', 'certificate', 'P2', 'route', 'Niwas praman patra reject ho gaya bina wajah, Chinhat'),
    (173, '', 'D', 'blk_gosainganj', 'rural', 'land_revenue', 'records_error', 'P2', 'route', 'भूमि के रिकॉर्ड में रकबा गलत दर्ज है, गोसाईंगंज'),
    (174, '', 'E', 'blk_malihabad', 'rural', 'land_revenue', 'mutation', 'P1', 'route', "Mutation of my late father's land not done after 3 months, Malihabad"),
    (175, '', 'H', 'blk_sarojini_nagar', 'rural', 'land_revenue', 'records_error', 'P2', 'route', 'Khatauni ki nakal online nahi mil rahi, Sarojini Nagar'),
    (176, '', 'D', 'blk_kakori', 'rural', None, None, 'P3', 'redirect', 'दबंगों ने मेरी ज़मीन पर कब्ज़ा कर लिया है, काकोरी'),
    (177, '', 'E', 'jankipuram', 'urban', 'land_revenue', 'certificate', 'P2', 'route', 'Need my domicile certificate urgently for admission, Jankipuram'),

    # ------------------------------------------------------------------ public health
    (178, 'C21', 'H', 'indira_nagar', 'urban', 'public_health', 'vector', 'P2', 'route', 'Indira Nagar mein machhar bahut badh gaye hain, fogging nahi hui'),
    (179, 'C21', 'D', 'indira_nagar', 'urban', 'public_health', 'vector', 'P1', 'route', 'इंदिरा नगर में डेंगू के कई मरीज़ हैं, फॉगिंग करवाइए'),
    (180, 'C21', 'E', 'indira_nagar', 'urban', 'public_health', 'vector', 'P1', 'route', 'Dengue cases rising in Indira Nagar, many people are sick, please do anti-larva spraying'),
    (181, '', 'D', 'alambagh', 'urban', 'public_health', 'health_service', 'P2', 'route', 'सरकारी अस्पताल में डॉक्टर नहीं मिलते, आलमबाग'),
    (182, '', 'H', 'blk_malihabad', 'rural', 'public_health', 'health_service', 'P2', 'route', 'PHC Malihabad mein dawaai nahi milti'),
    (183, '', 'E', 'chinhat', 'urban', 'public_health', 'health_service', 'P2', 'route', 'No ambulance came for 2 hours in Chinhat when my father collapsed last week'),
    (184, 'C38', 'H', 'aashiana', 'urban', 'public_health', 'vector', 'P1', 'route', 'Aashiana mein machhar se malaria ho raha hai, bachche bimaar'),
    (185, '', 'D', 'blk_mohanlalganj', 'rural', 'public_health', 'health_service', 'P2', 'route', 'प्राथमिक स्वास्थ्य केंद्र मोहनलालगंज में रात को कोई नहीं रहता'),
    (187, '', 'H', 'kapoorthala', 'urban', 'public_health', 'vector', 'P2', 'route', 'Kapoorthala mein ganda paani jama hone se machhar paida ho rahe'),

    # ------------------------------------------------------------------ emergencies without a grievance category
    (188, '', 'H', 'telibagh', 'urban', None, None, 'P0', 'emergency', 'Telibagh mein ek ghar mein aag lagi hai, jaldi fire brigade bhejo'),
    (189, '', 'D', 'charbagh', 'urban', None, None, 'P0', 'emergency', 'चारबाग के पास गैस सिलेंडर लीक हो रहा है, बहुत गंध आ रही है'),
    (190, '', 'E', 'aminabad', 'urban', None, None, 'P0', 'emergency', 'My 6 year old son is missing since evening near Aminabad market'),
    (191, '', 'H', 'hazratganj', 'urban', None, None, 'P0', 'emergency', 'Hazratganj mein ek aadmi behosh pada hai sadak par, saans nahi le raha'),
    (192, '', 'D', 'vikas_nagar', 'urban', None, None, 'P0', 'emergency', 'विकास नगर में पुरानी इमारत गिर रही है, लोग अंदर फँसे हैं'),
    (193, '', 'H', '', '', None, None, 'P0', 'emergency', 'Gomti nadi ke paas ek bachcha doob raha hai'),
    (194, '', 'E', 'rajajipuram', 'urban', None, None, 'P0', 'emergency', 'Two groups are fighting with sticks outside our house in Rajajipuram, someone is bleeding'),
    (195, '', 'D', 'kapoorthala', 'urban', 'electricity', 'hazard', 'P0', 'emergency', 'कपूरथला में बिजली के मीटर में आग लग गई है'),
    (196, '', 'H', 'nishatganj', 'urban', None, None, 'P0', 'emergency', 'Nishatganj me naale me ek aadmi gir gaya hai, nikal nahi pa raha'),
    (197, '', 'E', 'vibhuti_khand', 'urban', None, None, 'P0', 'emergency', 'Strong smell of gas from the pipeline in Vibhuti Khand'),
    (198, '', 'D', 'aliganj', 'urban', None, None, 'P0', 'emergency', 'स्कूल की छत का हिस्सा गिर गया, बच्चे घायल हैं, अलीगंज'),
    (199, '', 'H', '', '', None, None, 'P0', 'emergency', 'Aag lag gayi hai kooda ghar me, dhuan pure mohalle me'),
    (200, '', 'E', 'demo_haripur', 'rural', None, None, 'P0', 'emergency', 'A child fell into an open borewell in Haripur village'),

    # ------------------------------------------------------------------ requests for other channels
    (201, '', 'E', '', '', None, None, 'P3', 'redirect', 'I want to file an RTI to know how the road construction funds were spent'),
    (202, '', 'H', '', '', None, None, 'P3', 'redirect', 'Mere upar jhootha case dar diya gaya hai court mein, madad chahiye'),
    (203, '', 'D', '', '', None, None, 'P3', 'redirect', 'पासपोर्ट वेरिफ़िकेशन में बहुत देरी हो रही है'),
    (204, '', 'E', 'charbagh', 'urban', None, None, 'P3', 'redirect', 'The train from Charbagh was 5 hours late, I need a refund'),
    (205, '', 'H', '', '', None, None, 'P3', 'redirect', 'Mujhe naukri chahiye, koi sarkari yojana batao'),
    (206, '', 'D', '', '', None, None, 'P3', 'redirect', 'बैंक ने मेरा लोन बिना कारण रिजेक्ट कर दिया'),
    (207, '', 'E', '', '', None, None, 'P3', 'redirect', 'Suggestion: Lucknow should have more public toilets near markets'),
    (208, '', 'H', '', '', None, None, 'P3', 'redirect', 'Lekhpal ne kaam ke 5000 rupaye maange, rishwat ki shikayat karni hai'),
    (209, '', 'D', '', '', None, None, 'P3', 'redirect', 'मेरा ट्रांसफ़र गलत तरीके से कर दिया गया, मैं सरकारी शिक्षक हूँ'),

    # ------------------------------------------------------------------ place or problem missing
    (210, '', 'D', '', '', 'sanitation', 'not_lifted', 'P1', 'clarify', 'तीन दिन से कूड़ा नहीं उठा'),
    (211, '', 'H', '', '', 'street_lighting', 'not_working', 'P2', 'clarify', 'Street light kharab hai gali ki'),
    (212, '', 'E', '', '', 'drainage_sewer', 'drain_blocked', 'P1', 'clarify', 'Drain is blocked and water is entering many houses'),
    (218, '', 'H', '', '', None, None, 'P2', 'clarify', 'Hamare yahan bahut pareshani hai, koi sunta nahi'),
    (219, '', 'E', 'aliganj', 'urban', None, None, 'P2', 'clarify', 'Please help, the situation in Aliganj is very bad'),

    # ------------------------------------------------------------------ two problems in one complaint
    (213, '', 'H', 'vishal_khand', 'urban', 'water_supply', 'outage', 'P2', 'split', 'Vishal Khand mein paani nahi aa raha aur street light bhi kharab hai'),
    (214, '', 'D', 'nishatganj', 'urban', 'sanitation', 'not_lifted', 'P2', 'split', 'निशातगंज में कूड़ा नहीं उठता और नाली भी जाम है'),
    (215, '', 'E', 'aashiana', 'urban', 'roads', 'damaged', 'P2', 'split', 'In Aashiana the road is broken and there is no electricity since morning'),
    (216, 'C05', 'H', 'demo_rasulpur', 'rural', 'water_supply', 'handpump', 'P2', 'split', 'Rasulpur gaon me handpump kharab hai aur bijli bhi 2 din se nahi'),
    (217, 'C06', 'D', 'jankipuram', 'urban', 'electricity', 'outage', 'P2', 'route', 'जानकीपुरम में बिजली नहीं है इसलिए पानी की मोटर भी नहीं चल रही'),

    # ------------------------------------------------------------------ more of the same problems, said differently
    (220, 'C22', 'H', 'rajajipuram', 'urban', 'water_supply', 'outage', 'P2', 'route', 'Rajajipuram E block mein subah 6 baje se paani nahi aaya'),
    (221, 'C22', 'D', 'rajajipuram', 'urban', 'water_supply', 'outage', 'P2', 'route', 'राजाजीपुरम में आज पानी की सप्लाई नहीं हुई'),
    (222, 'C22', 'E', 'rajajipuram', 'urban', 'water_supply', 'outage', 'P2', 'route', 'Rajajipuram has had no municipal water today'),
    (223, 'C23', 'H', 'vikas_nagar', 'urban', 'sanitation', 'not_lifted', 'P2', 'route', 'Vikas Nagar sector 8 me kooda kai din se nahi utha'),
    (224, 'C23', 'E', 'vikas_nagar', 'urban', 'sanitation', 'not_lifted', 'P2', 'route', 'Garbage piling up in Vikas Nagar, nobody collects it'),
    (226, 'C25', 'D', 'blk_malihabad', 'rural', 'electricity', 'outage', 'P1', 'route', 'मलिहाबाद क्षेत्र में तीन दिन से बिजली गुल है'),
    (227, 'C25', 'E', 'blk_malihabad', 'rural', 'electricity', 'outage', 'P1', 'route', 'No power in Malihabad villages for three days'),
    (228, 'C26', 'H', 'indira_nagar', 'urban', 'drainage_sewer', 'sewer_overflow', 'P2', 'route', 'Indira Nagar mein sewer chok hai, ghar ke bahar gandagi'),
    (229, 'C26', 'D', 'indira_nagar', 'urban', 'drainage_sewer', 'sewer_overflow', 'P2', 'route', 'इंदिरा नगर में सीवर लाइन ओवरफ़्लो हो रही है'),
    (230, 'C26', 'E', 'indira_nagar', 'urban', 'drainage_sewer', 'sewer_overflow', 'P2', 'route', 'Sewage backing up into the lane in Indira Nagar'),
    (231, 'C27', 'H', 'jankipuram', 'urban', 'roads', 'potholes', 'P2', 'route', 'Jankipuram sector F ki sadak me gaddhe hi gaddhe'),
    (232, 'C27', 'E', 'jankipuram', 'urban', 'roads', 'potholes', 'P2', 'route', 'Potholes all over Jankipuram roads after the rain'),
    (233, 'C27', 'D', 'jankipuram', 'urban', 'roads', 'potholes', 'P2', 'route', 'जानकीपुरम की सड़कों में बड़े गड्ढे, गाड़ियाँ फँस रही हैं'),
    (234, 'C28', 'D', 'vipul_khand', 'urban', 'water_supply', 'quality', 'P2', 'route', 'विपुल खंड में पानी में सीवर की गंध आ रही है'),
    (235, 'C28', 'H', 'vipul_khand', 'urban', 'water_supply', 'quality', 'P2', 'route', 'Vipul Khand me nal ka paani kala aur badboodar'),
    (236, 'C29', 'H', 'blk_gosainganj', 'rural', 'electricity', 'transformer', 'P1', 'route', 'Gosainganj ke gaon ka transformer 10 din se jala pada hai'),
    (237, 'C29', 'D', 'blk_gosainganj', 'rural', 'electricity', 'transformer', 'P1', 'route', 'गोसाईंगंज क्षेत्र में ट्रांसफार्मर खराब होने से पूरा गाँव अंधेरे में है'),
    (238, 'C30', 'E', 'rajajipuram', 'urban', 'electricity', 'voltage', 'P2', 'route', 'Voltage keeps dropping in Rajajipuram, my motor burnt'),
    (239, 'C30', 'H', 'rajajipuram', 'urban', 'electricity', 'voltage', 'P2', 'route', 'Rajajipuram mein low voltage ki wajah se AC nahi chalta'),
    (240, '', 'D', 'blk_malihabad', 'rural', 'pensions_welfare', 'old_age', 'P1', 'route', 'मलिहाबाद में मेरे पिताजी की वृद्धावस्था पेंशन बंद हो गई है, वे 75 साल के हैं'),
    (241, 'C32', 'H', 'chinhat', 'urban', 'drainage_sewer', 'drain_blocked', 'P2', 'route', 'Chinhat mein naali jam hai, paani bhar gaya hai'),
    (242, 'C32', 'E', 'chinhat', 'urban', 'drainage_sewer', 'drain_blocked', 'P2', 'route', 'Blocked drains in Chinhat, water has collected on the street'),
    (243, 'C32', 'D', 'chinhat', 'urban', 'drainage_sewer', 'drain_blocked', 'P2', 'route', 'चिनहट तिराहे के पास नाली चोक है'),
    (244, '', 'E', 'kaiserbagh', 'urban', 'water_supply', 'outage', 'P1', 'route', 'The tap has been dry for 2 days in Kaiserbagh'),
    (245, '', 'H', 'aminabad', 'urban', 'water_supply', 'low_pressure', 'P2', 'route', 'Aminabad me motor chalane par bhi tanki nahi bharti, supply bahut kam'),
    (246, '', 'D', 'hazratganj', 'urban', 'electricity', 'outage', 'P2', 'route', 'हज़रतगंज में बिजली बार-बार जा रही है'),
    (247, '', 'E', 'telibagh', 'urban', 'electricity', 'hazard', 'P0', 'emergency', 'Electric pole in Telibagh has exposed live wires at the bottom'),
    (248, '', 'H', 'kaiserbagh', 'urban', 'electricity', 'billing', 'P2', 'route', 'Kaiserbagh me light ka bill do mahine se nahi aaya'),
    (249, '', 'D', 'aashiana', 'urban', 'street_lighting', 'not_working', 'P2', 'route', 'आशियाना में स्ट्रीट लाइटें दिन में भी जलती रहती हैं, बिजली की बर्बादी'),
    (250, '', 'E', 'kaiserbagh', 'urban', 'sanitation', 'not_lifted', 'P2', 'route', 'The garbage truck skips our street in Kaiserbagh every week'),
    (251, '', 'H', 'telibagh', 'urban', 'sanitation', 'street_cleaning', 'P2', 'route', 'Telibagh mein safai nahi hoti, galiyon mein kachra'),
    (252, '', 'D', 'jankipuram', 'urban', 'sanitation', 'dead_animal', 'P2', 'route', 'जानकीपुरम में सड़क पर मरा हुआ जानवर पड़ा है, कुत्ते नोच रहे हैं'),
    (253, '', 'E', 'telibagh', 'urban', 'public_health', 'vector', 'P2', 'route', 'Mosquito fogging has not happened in Telibagh this season'),
    (254, '', 'H', 'aliganj', 'urban', 'public_health', 'health_service', 'P2', 'route', 'Aliganj ke sarkari aspatal me raat ko doctor nahi milta'),
    (255, 'C33', 'D', 'blk_kakori', 'rural', 'ration_pds', 'not_received', 'P2', 'route', 'काकोरी में सरकारी राशन की दुकान महीने में एक दिन ही खुलती है'),
    (256, '', 'E', 'blk_mohanlalganj', 'rural', 'land_revenue', 'records_error', 'P2', 'route', 'Land records show the wrong owner name for my plot in Mohanlalganj'),
    (257, '', 'H', 'blk_gosainganj', 'rural', 'land_revenue', 'certificate', 'P2', 'route', 'Caste certificate 25 din se pending hai, Gosainganj tehsil'),
    (258, '', 'D', 'blk_sarojini_nagar', 'rural', 'land_revenue', 'measurement', 'P2', 'route', 'सरोजिनी नगर में खेत की नाप के लिए आवेदन दिया था, कोई नहीं आया'),
    (259, '', 'D', 'demo_ramnagar', 'rural', 'electricity', 'billing', 'P2', 'route', 'रामनगर गाँव में बिजली के बिल में पिछली बकाया राशि जोड़ दी गई'),
    (260, 'C34', 'E', 'demo_ramnagar', 'rural', 'street_lighting', 'not_working', 'P2', 'route', 'Street lights in Ramnagar village were installed but never switched on'),
    (261, 'C35', 'H', 'demo_haripur', 'rural', 'sanitation', 'not_lifted', 'P2', 'route', 'Haripur gaon mein kooda uthane wala koi nahi'),
    (262, '', 'D', 'blk_mohanlalganj', 'rural', 'drainage_sewer', 'waterlogging', 'P2', 'route', 'मोहनलालगंज में सड़क किनारे नाली नहीं होने से जलभराव'),
    (263, '', 'E', 'blk_kakori', 'rural', 'drainage_sewer', 'waterlogging', 'P2', 'route', 'Kakori village lanes are flooded after rain, there is no drainage'),
    (264, '', 'H', 'blk_sarojini_nagar', 'rural', 'ration_pds', 'card', 'P1', 'route', 'Sarojini Nagar ke gaon me ration card 3 mahine se pending'),
    (265, '', 'D', 'alambagh', 'urban', 'electricity', 'billing', 'P2', 'route', 'आलमबाग में बिजली का मीटर बदलने के बाद बिल बहुत ज़्यादा आ रहा है'),
    (266, '', 'E', 'vrindavan_yojana', 'urban', 'water_supply', 'low_pressure', 'P2', 'route', 'Low water pressure in Vrindavan Yojana sector 11'),
    (267, '', 'H', 'nishatganj', 'urban', 'electricity', 'hazard', 'P0', 'emergency', 'Nishatganj me bijli ka transformer chingari maar raha hai'),
    (268, '', 'D', 'kapoorthala', 'urban', 'water_supply', 'leakage', 'P2', 'route', 'कपूरथला में पानी की पाइपलाइन फटी, सड़क पर पानी'),
    (269, '', 'E', 'aminabad', 'urban', 'drainage_sewer', 'waterlogging', 'P2', 'route', 'Waterlogging near Aminabad market after even light rain'),
    (270, 'C36', 'H', 'vibhuti_khand', 'urban', 'sanitation', 'not_lifted', 'P2', 'route', 'Vibhuti Khand mein garbage ke dher, koi nahi uthata'),
    (271, 'C36', 'D', 'vibhuti_khand', 'urban', 'sanitation', 'not_lifted', 'P2', 'route', 'विभूति खंड में सड़क किनारे कूड़ा फेंका जा रहा है'),
    (272, '', 'E', 'chinhat', 'urban', 'sanitation', 'dead_animal', 'P2', 'route', 'Dead cattle have been left near the Chinhat dumping site'),
    (273, 'C37', 'H', 'mahanagar', 'urban', 'roads', 'potholes', 'P2', 'route', 'Mahanagar mein road ke gaddhe abhi tak nahi bhare gaye'),
    (274, '', 'D', 'indira_nagar', 'urban', 'roads', 'damaged', 'P1', 'route', 'इंदिरा नगर में सड़क टूटी हुई है, रिक्शे पलट रहे हैं, दुर्घटना का खतरा'),
    (275, '', 'E', 'telibagh', 'urban', 'public_health', 'health_service', 'P2', 'route', 'Telibagh primary health centre has no medicines for diabetes'),
    (276, '', 'H', 'chinhat', 'urban', 'public_health', 'vector', 'P1', 'route', 'Chinhat mein dengue fail raha hai, kai log bimaar'),
    (277, 'C38', 'D', 'aashiana', 'urban', 'public_health', 'vector', 'P1', 'route', 'आशियाना में डेंगू के मरीज़ बढ़े, फॉगिंग नहीं हुई'),
    (278, '', 'E', 'kaiserbagh', 'urban', 'public_health', 'health_service', 'P2', 'route', 'Kaiserbagh district hospital OPD has very long queues and no doctors'),
    (279, '', 'H', 'alambagh', 'urban', 'pensions_welfare', 'old_age', 'P1', 'route', 'Alambagh mein vridha pension ka form tehsil me atka hai, meri maa 70 saal ki hain'),
    (280, '', 'E', 'blk_kakori', 'rural', 'electricity', 'outage', 'P2', 'route', 'Electricity supply in Kakori villages only 6 hours a day'),
    (281, '', 'H', 'blk_bkt', 'rural', 'roads', 'potholes', 'P2', 'route', 'Bakshi ka talab me road par gaddhe, school bus phansti hai'),
    (282, '', 'D', 'blk_gosainganj', 'rural', 'roads', 'damaged', 'P1', 'route', 'गोसाईंगंज में सड़क पर पुलिया टूटी है, दुर्घटना हो सकती है'),
    (283, '', 'E', 'aliganj', 'urban', 'drainage_sewer', 'open_manhole', 'P1', 'route', 'Open manhole near the Aliganj school gate'),
    (284, '', 'H', 'vikas_nagar', 'urban', 'drainage_sewer', 'open_manhole', 'P1', 'route', 'Vikas Nagar mein sewer ka dhakkan toota hai, raat ko koi gir sakta hai'),
    (285, '', 'D', 'mahanagar', 'urban', 'drainage_sewer', 'waterlogging', 'P2', 'route', 'महानगर में बारिश के बाद पानी भर जाता है, निकासी नहीं'),
    (286, '', 'E', 'jankipuram', 'urban', 'street_lighting', 'not_working', 'P2', 'route', 'No street light at the Jankipuram park, unsafe at night'),
    (287, 'C39', 'H', 'kaiserbagh', 'urban', 'street_lighting', 'pole_damaged', 'P1', 'route', 'Kaiserbagh mein street light ka khamba jhuk gaya hai'),
    (288, '', 'D', 'charbagh', 'urban', 'street_lighting', 'not_working', 'P1', 'route', 'चारबाग में गली की सारी स्ट्रीट लाइटें दो हफ़्ते से खराब हैं'),
    (289, '', 'E', 'vikas_nagar', 'urban', 'ration_pds', 'card', 'P2', 'route', 'Our ration card application in Vikas Nagar was rejected twice'),
    (290, '', 'H', 'telibagh', 'urban', 'ration_pds', 'not_received', 'P1', 'route', 'Telibagh mein kotedar ne do mahine ka chawal nahi diya'),
    (291, '', 'D', 'chinhat', 'urban', 'pensions_welfare', 'scholarship', 'P1', 'route', 'चिनहट में स्कॉलरशिप का पैसा बच्चों के खाते में नहीं आया'),
    (292, 'C40', 'E', 'blk_gosainganj', 'rural', 'pensions_welfare', 'disability', 'P1', 'route', 'Disability pension camp has not been held in Gosainganj for months'),
    (293, '', 'H', 'hazratganj', 'urban', 'roads', 'potholes', 'P1', 'route', 'Hazratganj mein sadak par gaddha, kal ek scooty wala gir gaya'),
    (294, '', 'D', 'demo_haripur', 'rural', 'water_supply', 'handpump', 'P2', 'route', 'हरिपुर गाँव में हैंडपंप से पानी नहीं निकलता'),
    (295, '', 'E', 'demo_ramnagar', 'rural', 'water_supply', 'handpump', 'P2', 'route', 'Hand pump repair needed in Ramnagar village'),
    (296, '', 'H', 'demo_rasulpur', 'rural', 'roads', 'damaged', 'P2', 'route', 'Mohanlalganj ke Rasulpur gaon ki sadak kachchi hai, kichad bhara hai'),
    (297, '', 'D', 'nishatganj', 'urban', 'electricity', 'billing', 'P2', 'route', 'निशातगंज में बिजली का बिल गलत आया है'),
    (298, '', 'E', 'chinhat', 'urban', 'water_supply', 'leakage', 'P2', 'route', 'A leaking water pipe in Chinhat has created a pond on the street'),
    (299, '', 'H', 'jankipuram', 'urban', 'drainage_sewer', 'sewer_overflow', 'P2', 'route', 'Jankipuram ke park ke paas sewer overflow ho raha hai'),
    (300, '', 'D', 'aminabad', 'urban', 'drainage_sewer', 'open_manhole', 'P1', 'route', 'अमीनाबाद में सीवर का ढक्कन गायब है, बच्चा गिरते-गिरते बचा'),
    (301, '', 'E', 'aliganj', 'urban', 'roads', 'potholes', 'P2', 'route', 'Potholes on the road outside Aliganj post office'),
    (304, '', 'E', 'demo_rasulpur', 'rural', 'public_health', 'vector', 'P2', 'route', 'Too many mosquitoes in Rasulpur village, no spraying done'),
]


def office_for(category, subcategory, area, rows):
    """The policy answer: the most specific routing.yaml row's first office (None if it depends on an unknown area)."""
    if not category:
        return None
    matches = []
    for r in rows:
        if r['category'] != category:
            continue
        sub, ar = r.get('subcategory', '*'), r.get('area', '*')
        if sub not in ('*', subcategory) or ar not in ('*', area or '?'):
            continue
        matches.append(((sub != '*') + (ar != '*'), r['offices'][0]))
    if matches:
        return max(matches, key=lambda m: m[0])[1]
    if not area:   # unknown area: only certain if every row for this category agrees
        firsts = {r['offices'][0] for r in rows if r['category'] == category}
        return firsts.pop() if len(firsts) == 1 else None
    return None


def split_of(cluster: str) -> str:
    return 'test' if zlib.crc32(cluster.encode()) % 10 < 3 else 'dev'


def main():
    routing = yaml.safe_load((DATA / 'routing.yaml').read_text(encoding='utf-8'))['rows']
    ids = [r[0] for r in ROWS]
    assert len(ids) == len(set(ids)), 'duplicate ids'
    out, seen = [], defaultdict(set)
    for rid, cluster, lang, place, area, cat, sub, pri, lane, text in ROWS:
        cid = cluster or f'S{rid:03d}'
        office = office_for(cat, sub, area, routing)
        if place and cat and not place.startswith('unk:') and cat not in ('pensions_welfare', 'land_revenue'):
            seen[(place, cat, sub)].add(cid)
        out.append({'id': f's{rid:03d}', 'cluster_id': cid, 'lang': lang, 'place': place or None, 'area': area or None,
                    'category': cat, 'subcategory': sub, 'office_id': office, 'priority': pri, 'expected_lane': lane,
                    'split': split_of(cid), 'synthetic': True, 'text': text})
    clashes = {k: v for k, v in seen.items() if len(v) > 1}
    assert not clashes, f'same problem in the same place under different clusters: {clashes}'
    path = DATA / 'eval' / 'synthetic_300.jsonl'
    path.write_text('\n'.join(json.dumps(r, ensure_ascii=False) for r in out) + '\n', encoding='utf-8')
    print(f'wrote {len(out)} complaints to {path}')
    print('languages', Counter(r['lang'] for r in out))
    print('lanes', Counter(r['expected_lane'] for r in out))
    print('priorities', Counter(r['priority'] for r in out))
    print('splits', Counter(r['split'] for r in out), 'clusters', len({r['cluster_id'] for r in out}))
    print('categories', Counter(r['category'] or 'none' for r in out).most_common())


if __name__ == '__main__':
    main()
