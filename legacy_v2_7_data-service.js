window.EDGE={mode:'demo',refreshMs:120000,endpoints:{odds:null,splits:null,injuries:null,weather:null,props:null,teamTotals:null},edges:[
['TEN','TEN @ NYG','+2.5 / +137 ML',32,61,'UNDERVALUED WATCH'],['PIT','CIN @ PIT','+3.5 / +161 ML',41,64,'KEY NUMBER WATCH'],['DAL','BAL @ DAL','+3.5 / +146 ML',35,58,'HOME DOG WATCH'],['TB','MIN @ TB','+1.5 / +112 ML',46,57,'PLUS-MONEY WATCH'],['DEN','LAR @ DEN','+2.5 / +127 ML',38,55,'HOME DOG WATCH']],
events:[['Market','Large handle/ticket divergence triggers review.','REPRICE'],['Injury','Material QB/inactive news forces game + prop recalculation.','HIGH'],['Line','Crossing 3 or 7 triggers a key-number alert.','HIGH'],['Weather','Wind/precipitation feeds totals and passing props.','CONTEXT']],
props:[['WR pool','Receiving yards / 70+ / 80+ / 100+'],['RB pool','Rushing yards / attempts / alt yards'],['QB pool','Pass yards / TD / completions'],['TE pool','Receptions / yards / TD'],['TD pool','Anytime / 2+ TD'],['Longshot pool','Plus-money alternate thresholds']],
teams:'ARI ATL BAL BUF CAR CHI CIN CLE DAL DEN DET GB HOU IND JAX KC LV LAC LAR MIA MIN NE NO NYG NYJ PHI PIT SEA SF TB TEN WAS'.split(' ')};
/* V2.7 football intelligence feature schema. These are feature definitions, not live claims. */
EDGE.footballIntel={windows:["season","last8","last5","last3"],
qb:["anya","epa_dropback","success_rate","cpoe","pressure_to_sack","deep_efficiency"],
rb:["snap_share","carry_share","yards_before_contact","missed_tackles","target_share","goal_line_share"],
receiver:["route_participation","target_share","targets_per_route","air_yard_share","yards_per_route","red_zone_share"],
matchup:["opp_epa","opp_success","pressure","blitz","explosives_allowed","coverage_or_front_tendency"],
environment:["expected_plays","expected_pass_rate","projected_team_points","spread","qb_status","injuries","weather","pace"],
form_matchup:["HOT_FAVORABLE","HOT_DIFFICULT","COLD_FAVORABLE","COLD_DIFFICULT","NEUTRAL"]};
