import yfinance as yf
import pandas as pd
import requests
from bs4 import BeautifulSoup
import matplotlib.pyplot as plt

# Get the S&P 500 tickers from Wikipedia
wiki_url = "https://en.wikipedia.org/wiki/List_of_S%26P_500_companies"
response = requests.get(wiki_url)
soup = BeautifulSoup(response.text, 'html.parser')

# Find the table with tickers
table = soup.find("table", {"id": "constituents"})
tickers = [row.find_all("td")[0].text.strip() for row in table.find_all("tr")[1:]]

# Download the latest stock data for all tickers
def fetch_stock_data(ticker):
    try:
        stock = yf.Ticker(ticker)
        data = stock.history(period="15y")  # Get 1-year historical data
        return data[['Close']].rename(columns={'Close': ticker})
    except Exception as e:
        print(f"Failed to get data for {ticker}: {e}")
        return None

# Fetch data for all companies
sp500_data = pd.concat([fetch_stock_data(ticker) for ticker in tickers if fetch_stock_data(ticker) is not None], axis=1)

# Save to CSV
sp500_data.to_csv("sp500_stock_prices.csv")

print("Downloaded S&P 500 stock data successfully!")