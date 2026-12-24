from train_models import train
if __name__=="__main__":
 print("Building NFL Edge historical models. This downloads historical NFL data and may take several minutes.")
 train()
 print("DONE. Restart backend/app.py and open the dashboard.")
