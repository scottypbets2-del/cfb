import urllib.request,re,html
UA={"User-Agent":"Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/124 Safari/537.36"}
for u in ["https://cfbupdate.com/sp-ratings","https://cfbupdate.com/robots.txt","https://cfbupdate.com/terms"]:
    try:
        t=urllib.request.urlopen(urllib.request.Request(u,headers=UA),timeout=40).read().decode('utf-8','replace')
        open('probe/ratings/'+re.sub(r'\W','_',u.split('//')[1])+'.txt','w').write(t)
        x=re.sub(r'\s+',' ',html.unescape(re.sub(r'<[^>]+>',' ',t)))
        print('###',u,len(t)); print(x[:2500])
    except Exception as e: print('###',u,'ERR',e)
