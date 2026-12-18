# Identifying the peak of the cycle
At some point in the cycle, about 9-15 months after a halving, bitcoin reaches a peak and then it starts falling. However, in approach 1, the "fall" was recognized too late as it happened very quickly (even though our signal was only the first time when the price was below both of the bands). If we identify the peak early, we can sell quickly before the dip happens. If you take a look at approach 1 in the first chart, we can see that there is a peak after the May 2020 halving, in early 2021. However, our current strategy sells way too late, where we gain less of a profit.

# Signal

1:

In order to identify this peak, we use the Pi Cycle Top indicator, which is made in 2019 by Philip Swift, a crypto analyst, by looking back at the 2013 and 2017 tops, so it's more of a trader's tool than a tested academic result. It uses two lines, both built from daily closing prices:
- The 111-day simple moving average (SMA), which is the average price over the last ~4 months and shows how fast the price has been moving lately.
- 2 times the 350-day SMA, which is the average price over the last ~year, doubled. You can think of this as the "too fast" line.

The name "Pi" comes from 350 ÷ 111 ≈ 3.15, which is close to π, so it's just a fun coincidence and not actual math. This signal is an indicator we want to use to identify peaks, which is actually perfect since it's perfect for the long-term spike we want to predict in the halving cycle.

2:

I made it so no selling can happen at all (bands or Pi Cycle) in the first 9 months after a halving. After those 9 months, selling works like normal again until the next halving. The reason is that M'bakob's paper found the peak usually happens about 9-15 months after a halving, so any sell signal before 9 months is probably just noise and not the actual top. This stops the bands from selling too early and making us buy back in at a higher price.

# Results
![alt text](images/approach-2.png)

The Pi Circle Firing only made a singular difference to our strategy, which is in the early 2021 peak. It sold a lot earlier during the peak, instead of when the drop was happening. However, in later 2021 it dropped then climbed up again for a second peak, so the Pi Circle didn't fire at this time. I feel like it's because of this rapid drop then increase that it didn't know this second peak. This signal is good assuming their is a single peak that happens, which is generally true for the halving cycle. So, this signal isn't nessecarily the best indicator as the bitcoin market more recently does have the high spikes that this expects. Even after the 2024 halving, the peak of the cycle was not detected by this signal either. This isn't overfitting since we are not doing this based on what we know, but could be a significant flaw of our strategy.

The after 9 months rule actually remove some losses that we had, mainly after the 2024 halving. This is because we know a peak will happen after 9 months, so we don't need to sell if the weekly candle dips below the bands, because we will expect it to move back up.

We did make a larger profit compared to approach-1, however we still can't say our strategy is good enough. We only beat 94% of randomly tested strategies, so p = 0.06 which is still greater than 0.05. There still isn't significant evidence to conclude that our strategy is actually better than randomly buying and selling bitcoin. We should try to minimize p as much as possible. 
