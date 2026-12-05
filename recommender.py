def get_card_recommendations(raw_cards: list[dict], user_data: dict) -> list[dict]:
    """
    Processes a list of raw credit card data, calculates estimated annual rewards,
    generates key reasons for recommendation, and returns a ranked list of top cards.

    Args:
        raw_cards: A list of dictionaries, where each dictionary represents a credit card
                   with all its details (name, reward_type, special_perks, fees, etc.).
        user_data: A dictionary containing user's collected information like
                   'spending_habits', 'preferred_benefits'.

    Returns:
        A list of dictionaries, where each dictionary represents a recommended card
        with 'card_name', 'issuer', 'joining_fee', 'annual_fee', 'reward_type',
        'estimated_annual_rewards', 'image_url', 'key_reasons', 'reward_simulation',
        'net_benefit', and 'affiliate_link'. The list is sorted by 'net_benefit'
        in descending order, limited to the top 5 unique cards.
    """
    ranked_cards = []

    raw_spending = user_data.get('spending_habits') or {}
    spending_habits = {}
    for k, v in raw_spending.items():
        if v is None or isinstance(v, bool):
            continue
        try:
            spending_habits[str(k).lower()] = float(v)
        except (ValueError, TypeError):
            continue
    user_data = {**user_data, 'spending_habits': spending_habits}

    total_monthly_spending = sum(spending_habits.values())
    user_preferred_benefits_set = {str(b).lower() for b in (user_data.get('preferred_benefits') or [])}

    for card in raw_cards:
        estimated_annual_rewards = 0
        key_reasons = []

        reward_type_lower = card['reward_type'].lower()
        special_perks_lower = (card.get('special_perks') or '').lower()

        if reward_type_lower == 'cashback':
            estimated_annual_rewards += (total_monthly_spending *
                                         card['reward_rate'] * 12)
            key_reasons.append(
                f"Offers a solid base cashback of {card['reward_rate']*100:.2f}% on general spends.")
            if 'online spends' in special_perks_lower:
                online_spends = user_data['spending_habits'].get('dining', 0) + \
                    user_data['spending_habits'].get('entertainment', 0) + \
                    user_data['spending_habits'].get('groceries', 0) + \
                    user_data['spending_habits'].get('travel', 0)
                estimated_annual_rewards += (online_spends * 0.01 * 12)
                key_reasons.append(
                    "Provides enhanced cashback for your online spending habits.")

        elif reward_type_lower == 'travel points':
            estimated_annual_rewards += (total_monthly_spending *
                                         card['reward_rate'] * 12) * 0.5
            key_reasons.append(
                "Earns valuable travel points, ideal for your travel preferences.")

        elif reward_type_lower == 'rewards':
            estimated_annual_rewards += (total_monthly_spending *
                                         card['reward_rate'] * 12) * 0.35
            key_reasons.append(
                "Offers versatile reward points for various redemption options.")
            if 'dining' in user_data['spending_habits'] and 'dining' in special_perks_lower:
                key_reasons.append("Accelerated rewards on dining expenses.")
            if 'groceries' in user_data['spending_habits'] and 'groceries' in special_perks_lower:
                key_reasons.append("Accelerated rewards on grocery purchases.")
            if 'movies' in special_perks_lower and ('entertainment' in user_data['spending_habits'] or 'outings/activities' in user_data['spending_habits']):
                key_reasons.append(
                    "Provides good benefits for movie and entertainment spends.")

        elif reward_type_lower == 'co-branded':
            if 'tata neu' in card['name'].lower() and ('dining' in user_data['spending_habits'] or 'groceries' in user_data['spending_habits']):
                estimated_annual_rewards += (user_data['spending_habits'].get(
                    'dining', 0) + user_data['spending_habits'].get('groceries', 0)) * 0.05 * 12
                key_reasons.append(
                    "Offers significant value-back on Tata Neu and its partner brands.")
            elif 'amazon pay icici' in card['name'].lower() and 'online shopping' in user_preferred_benefits_set:
                online_shopping_spends = user_data['spending_habits'].get(
                    'dining', 0) + user_data['spending_habits'].get('groceries', 0) + user_data['spending_habits'].get('entertainment', 0)
                estimated_annual_rewards += online_shopping_spends * 0.03 * 12
                key_reasons.append(
                    "Excellent for Amazon spending and general online shopping, matching your preferences.")
            else:
                estimated_annual_rewards += (total_monthly_spending *
                                             card['reward_rate'] * 12) * 0.6
                key_reasons.append(
                    "Provides specialized co-branded benefits and rewards.")

        elif reward_type_lower == 'fuel':
            fuel_spending = user_data['spending_habits'].get('fuel', 0)
            if fuel_spending > 0:
                estimated_annual_rewards += (fuel_spending *
                                             card['reward_rate'] * 12)
                key_reasons.append(
                    f"Offers substantial savings on fuel (approx. {card['reward_rate']*100:.2f}% value back).")
            else:
                key_reasons.append(
                    "Primarily a fuel card, but offers other general benefits suitable for your profile.")

        benefit_reasons = (
            ('lounge access', 'lounge access' in special_perks_lower,
             "Includes valuable airport lounge access."),
            ('travel', 'travel points' in reward_type_lower or 'travel' in special_perks_lower,
             "Features strong travel benefits, including potential lounge access."),
            ('cashback', 'cashback' in reward_type_lower,
             "Offers good cashback opportunities on your spends."),
            ('amazon vouchers', 'amazon vouchers' in special_perks_lower,
             "Comes with valuable Amazon vouchers."),
            ('dining', 'dining' in special_perks_lower,
             "Ideal for dining discounts and rewards."),
            ('movies', 'movies' in special_perks_lower,
             "Offers specific benefits for movie tickets."),
            ('fuel', 'fuel' in special_perks_lower,
             "Provides significant savings on fuel expenses."),
        )
        for benefit, matches, reason in benefit_reasons:
            if benefit in user_preferred_benefits_set and matches:
                key_reasons.append(reason)

        key_reasons = list(dict.fromkeys(key_reasons))
        if not key_reasons:
            key_reasons.append(
                "A strong all-around card based on your overall financial profile.")

        joining_fee = float(card['joining_fee'])
        annual_fee = float(card['annual_fee'])
        estimated_annual_rewards = round(float(estimated_annual_rewards), 2)
        net_annual_benefit = round(
            estimated_annual_rewards - (joining_fee + annual_fee), 2
        )

        if net_annual_benefit >= 0 or (joining_fee <= 750 and annual_fee <= 750):
            ranked_cards.append({
                "card_name": card['name'],
                "issuer": card.get('issuer', ''),
                "joining_fee": joining_fee,
                "annual_fee": annual_fee,
                "reward_type": card.get('reward_type', ''),
                "estimated_annual_rewards": estimated_annual_rewards,
                "image_url": card['image_url'],
                "key_reasons": ", ".join(key_reasons),
                "reward_simulation": f"You could potentially save/earn up to Rs. {net_annual_benefit:,.2f} per year!",
                "net_benefit": net_annual_benefit,
                "affiliate_link": card['affiliate_link']
            })

    unique_cards = {}
    for card in ranked_cards:
        card_name = card['card_name']
        if card_name not in unique_cards or card['net_benefit'] > unique_cards[card_name]['net_benefit']:
            unique_cards[card_name] = card

    recommendations = sorted(list(unique_cards.values()),
                             key=lambda x: x['net_benefit'], reverse=True)[:5]

    return recommendations
