import asyncio
import sys
from importlib import import_module

SITES = {
    'apple.com': 'entertainment.appletv',
    'aslbloom.com': 'learning.aslbloom',
    'bbc.com': 'news.bbc',
    'besoccer.com': 'sports.besoccer',
    'cake.day': 'learning.cakeapp',
    'classdojo.com': 'learning.classdojo',
    'codecademy.com': 'dev.codecademy',
    'coursera.org': 'learning.coursera',
    'crazygames.com': 'gaming.crazygames',
    'disqus.com': 'community.disqus',
    'dropbox.com': 'other.dropbox',
    'duolingo.com': 'learning.duolingo',
    'espn.com': 'sports.espn',
    'faproulette.co': 'adult.faproulette',
    'flipboard.com': 'news.flipboard',
    'hackerearth.com': 'dev.hackerearth',
    'hackerrank.com': 'dev.hackerrank',
    'hackthebox.com': 'dev.hackthebox',
    'howtogeek.com': 'dev.howtogeek',
    'huggingface.co': 'dev.huggingface',
    'justwatch.com': 'entertainment.justwatch',
    'komoot.com': 'travel.komoot',
    'lovenudgeapp.com': 'social.lovenudge',
    'marca.com': 'sports.marca',
    'medal.tv': 'gaming.medal',
    'mewe.com': 'social.mewe',
    'mixcloud.com': 'music.mixcloud',
    'myanimelist.net': 'entertainment.myanimelist',
    'myfitnesspal.com': 'fitness.myfitnesspal',
    'nba.com': 'sports.nba',
    'neocities.org': 'hosting.neocities',
    'okcupid.com': 'dating.okcupid',
    'pinterest.com': 'social.pinterest',
    'polarsteps.com': 'travel.polarsteps',
    'rappi.com': 'shopping.rappi',
    'redtube.com': 'adult.redtube',
    'rubygems.org': 'dev.rubygems',
    'screener.in': 'other.screener',
    'skyscanner.net': 'travel.skyscanner',
    'sunnxt.com': 'entertainment.sunnxt',
    'tube8.com': 'adult.tube8',
    'wondershare.com': 'dev.wondershare',
    'wordpress.com': 'dev.wordpress',
    'youporn.com': 'adult.youporn',
}
MARKS = {'TAKEN': '+', 'AVAILABLE': '-'}


async def ask(site, module, email):
    try:
        code = vars(import_module(f'user_scanner.email_scan.{module}'))
        check = next(code[name] for name in code if name.startswith('validate_'))
        mark = MARKS.get((await check(email)).status.name, 'x')
    except Exception:
        mark = 'x'
    print(f'[{mark}] {site}', flush=True)


async def main(email):
    await asyncio.gather(*(ask(site, module, email) for site, module in SITES.items()))


if __name__ == '__main__':
    asyncio.run(main(sys.argv[1]))
