# Topic: Is there systematic evidence to show returns are different over months as investors reacting to Bitcoin halving, and can we create a strategy based on what we know?
When the bitcoin mining reward is cut in half, miners create fewer new coins, so fewer new coins are available to sell. Over the following ~12-18 months, prices tend to rise as people see the reduced supply as good for bitcoin, and excitement, media attention and speculation attract more and more buyers (M'bakob, 2024). The price usually rises far more than the supply cut alone would justify. Once new buyers run out, long-term holders sell their profits, and traders who bought with borrowed money are forced to sell, so prices fall for about a year until the selling is exhausted.

Currently (Fall 2026), bitcoin has a downward trend due to what's going on around us: it's because high interest rates pull people away from riskier assets (like bitcoin and all crypto). so like, if interest rates are low, why put money in savings accounts, a 1% interest rate does nothing. But if interest rates are high, then it's like why am I risking my money on bitcoin? In 2020, when COVID happened, bitcoin spiked because interest rates were really low (maybe I could look into this in a future approach, but it's important to note that although the cycle happens). I didn't really think of other factors in my strategy like this but I think it's important to know them.

I decided to research more into why this proccess happens, essentially trying to determine if there is significant evidence that shows returns are systematically different over the course of several months.


## Research papers

**M'bakob, G. B. (2024). Bubbles in Bitcoin and Ethereum: The role of halving in the formation of super cycles. *Sustainable Futures*, 7, 100178. https://doi.org/10.1016/j.sftr.2024.100178**

So basically, this paper looked at Bitcoin and Ethereum prices from 2013 to 2022 to see if they move in repeating boom-and-bust cycles, and if the halving has anything to do with it. They found big boom years in 2013, 2017 and 2021, with a cycle of about 3.4-3.5 years (so close to every four years, but not exactly), and the price peaks came about 9-13 months after each halving. To measure the cycle, they used a Hodrick-Prescott filter, which basically draws a smooth trend line through the price and measures how far price swings above and below it, and they double-checked the cycle length with a second method (RSI), which gave a similar answer (about 3 years and 4 months vs 3.4 years). They also measured how much people were googling "halving" and tested whether that search interest helps explain Bitcoin's price swings using a regression model called ARDL, which looks at how today's price cycle relates to its own past values and to past search interest. The halving effect came out statistically significant for Bitcoin (p ≈ 0.03), meaning if the halving had no real connection to the price cycle, there would only be about a 3% chance of seeing a link this strong by luck, which is below the usual 5% cutoff. They found the same for Ethereum's price (p ≈ 0.03), but not for Ethereum's trading volume or market size. This suggests that excitement around the halving might help drive the booms, but it doesn't prove it, since rising prices could also be what makes people google the halving. This supports what I'm researching: Bitcoin's returns don't seem to be random over the months after a halving, but follow a repeating pattern of strong gains followed by a crash.

**Rabinovich, A. (2025). Bitcoin cyclicality and investment strategy. *Finance, Accounting and Business Analysis*, 7(2), 250–282. https://doi.org/10.37075/FABA.2025.2.10**

This paper built a trading strategy around Bitcoin's halving cycles and tested it against just buying and holding, using daily Bitcoin prices from 2012 to 2025. The strategy is either fully in Bitcoin or fully in cash, and it uses a bunch of technical indicators (like moving averages, RSI and MACD) to decide when to buy and sell, with some rules only kicking in at certain points after a halving. They found the strategy beat buy and hold, averaging about 109% a year vs 67% when tested one year at a time, and it lost way less in crash years (like -23% vs -64% for Bitcoin in 2022). One thing to keep in mind is that they didn't include trading fees or taxes, which would bring their returns down a bit. I decided to use some ideas from this strategy and some ideas of my own to create my own.

# The Strategy (Basic Approach)
This first strategy doesn't really take into consideration about the existance of a cycle, but it will built off of this later on. Suppose that a "candle" represents the closing price after a week. 

SMA (Simple Moving Average)
First, suppsoe we kept track of a 20-week moving average (so it would just be the sum of the last 20 week averages divided by 20). This is so we can keep track of the past prices, make sense

EMA (Exponential Moving Average)
Then, we know the volatility of bitcoin, so we also should have a way to weigh more recent candles (say candles from 1-2 weeks ago) to have a weighted moving average to weigh the most recent ones. We can develop an algorithm in python for this.

So, we have the EMA and SMA keeping track of average prices in the last 20 weeks. These are like "bands". We can say if a candle price is above the bands, its a bullish market (prices are rising) and if they are below the bands, its a bearish market (prices are falling)

We use these two bands to track open prices in order to avoid buying and selling at small increases/decreases. If the price is within the bands then we know that the price is around steady compared to the last 20 weeks' average, and we don't need to buy or sell because of a small increase or decrease

# Signal
Buy:
When an open for a weekly candle is above for more than 2 weeks in a row.

Sell:
When a weekly candle opens below a band. When you sell in this strategy, 100% of the money goes into the S&P 500 (so there is no sitting cash)

This strategy assumes that a single person always puts all of their money ($10,000) into the strategy, so at any moment they're either 100% in Bitcoin or 100% in the S&P 500, never split between the two. I also created a Monte Carlo simulation that makes 5,000 fake strategies to check if our timing is actually smart or just lucky. Each fake strategy starts on the same day (May 11, 2020) with the same $10,000, and switches out of Bitcoin and into the S&P 500 for the exact same amount of time as our strategy, but at completely random dates instead of the dates our band rules picked. Every fake strategy also pays the same 0.1% fee on each trade, so the only difference between them and our strategy is when the buying and selling happens. If our strategy ends up with more money than almost all of the fake ones (95%+), then the band timing actually matters, but if it lands somewhere in the middle, we basically just got lucky.

# Results
![alt text](images/approach-1.png)

To check if the band strategy's timing was actually smart, I treated the Monte Carlo simulation like a hypothesis test. The null hypothesis is that the band strategy's timing is no better than random timing. In statistics we usually use an alpha value of 0.05, which means we only say a result is "real" if there's less than a 5% chance of getting it by luck. In this test, the p-value is just the percentage of random strategies that did as well as or better than ours, so if the band strategy beat at least 95% of the 5,000 random strategies, we'd have p < 0.05 and could say the timing actually matters.

The band strategy beat 81% of the random strategies, which means about 20% of them did just as well or better, so p ≈ 0.19. Since 0.19 is bigger than 0.05, we can't reject the null hypothesis, meaning there isn't enough evidence to say the band's timing is better than just switching between Bitcoin and the S&P 500 at random times. Even though the band strategy ended with more money than buy and hold, and only 31% of the random strategies beat buy and hold, the result could still just be luck, especially since the strategy only made a few trades over about 6 years.
