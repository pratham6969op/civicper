day=int(input("Enter a day:"))
month=int(input("Enter a month:"))
year=int(input("Enter a year:"))
day_=()
if 1<=month<=12:
    month_=True
    if year%4==0:
        if month==2:
            if 1<=day<=29:
                day_=True
            else:
                day_=False
        elif month in(4,6,9,11):
            if 1<=day<=30:
                day_=True
            else:
                day_=False
        else:
            if 1<=day<=31:
                day_=True
            else:
                day_=False
    else:
        if month==2:
            if 1<=day<=28:
                day_=True
            else:
                day_=False
        elif month in(4,6,9,11):
            if 1<=day<=30:
                day_=True
            else:
                day_=False
        else:
            if 1<=day<=31:
                day_=True
            else:
                day_=False
else:
    month_=False

if day_ is True and month_ is True:
    print("VAlid date")
else:
    print("Invalid")


